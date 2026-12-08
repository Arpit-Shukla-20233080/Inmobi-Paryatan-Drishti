"""Sequential, local-only Ollama feasibility checks using generic text."""

import argparse
import ctypes
import json
import platform
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import httpx

SCHEMA = {
    "type": "object",
    "properties": {"color": {"type": "string", "enum": ["blue"]}, "count": {"type": "integer"}},
    "required": ["color", "count"],
    "additionalProperties": False,
}
OBSERVATION_SCHEMA = {
    "type": "object",
    "properties": {"blocked": {"type": "boolean"}, "cause": {"type": "string"}},
    "required": ["blocked", "cause"],
    "additionalProperties": False,
}
CASES = (
    ("basic", "Reply with exactly this word: ready", None),
    ("json", 'Return JSON for two blue tiles, using fields "color" and "count".', SCHEMA),
    (
        "inspection",
        "A broken latch prevents the workshop door from closing. Handover cannot proceed. "
        'Return JSON with boolean "blocked" and string "cause". Copy the two words naming the fault '
        "verbatim from the observation, as one contiguous substring in the original word order.",
        OBSERVATION_SCHEMA,
    ),
)


def gpu_sample() -> list[dict]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return []
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,driver_version,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            check=True, text=True, capture_output=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    keys = ("name", "driver", "utilization_pct", "vram_used_mib", "vram_total_mib")
    return [dict(zip(keys, (field.strip() for field in row.split(",")), strict=True)) for row in result.stdout.splitlines()]


def system_ram_sample() -> dict | None:
    if platform.system() != "Windows":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
            ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
            ("page_file", ctypes.c_uint64), ("available_page_file", ctypes.c_uint64),
            ("virtual", ctypes.c_uint64), ("available_virtual", ctypes.c_uint64),
            ("available_extended_virtual", ctypes.c_uint64),
        ]

    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return {
        "total_mib": round(status.total / 2**20),
        "used_mib": round((status.total - status.available) / 2**20),
    }


def validate(case: str, response: str) -> bool:
    if case == "basic":
        return response.strip().lower().rstrip(".") == "ready"
    try:
        data = json.loads(response)
    except (TypeError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    if case == "json":
        return data == {"color": "blue", "count": 2} and type(data["count"]) is int
    return data == {"blocked": True, "cause": "broken latch"} and data["blocked"] is True


def perform_case(client, args, case, prompt, schema, load_state):
    stop = threading.Event()
    samples = []
    ram_samples = []

    def sample():
        while not stop.is_set():
            samples.extend(gpu_sample())
            ram = system_ram_sample()
            if ram is not None:
                ram_samples.append(ram["used_mib"])
            stop.wait(1)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    started = perf_counter()
    result = {"case": case, "load_state": load_state}
    body = {
        "model": args.model, "prompt": prompt, "stream": False, "keep_alive": "5m",
        "options": {"temperature": 0, "num_ctx": args.context_length, "num_predict": 80},
    }
    if schema:
        body["format"] = schema
    try:
        response = client.post("/api/generate", json=body, timeout=args.timeout)
        response.raise_for_status()
        data = response.json()
        timing_fields = ("total_duration", "load_duration", "prompt_eval_duration", "eval_duration")
        for key in timing_fields:
            duration = data.get(key)
            result[f"{key}_ms"] = duration / 1_000_000 if isinstance(duration, (int, float)) else None
        output_tokens = data.get("eval_count")
        generation_ns = data.get("eval_duration")
        result.update(
            valid=validate(case, data.get("response", "")),
            response=data.get("response", ""),
            generated_tokens=output_tokens,
            tokens_per_second=output_tokens * 1e9 / generation_ns if output_tokens is not None and generation_ns else None,
            done_reason=data.get("done_reason"),
            timeout=False,
        )
    except (httpx.HTTPError, ValueError) as exc:
        result.update(valid=False, error=type(exc).__name__, timeout=isinstance(exc, httpx.TimeoutException))
    finally:
        result["request_ms"] = round((perf_counter() - started) * 1000, 2)
        stop.set()
        sampler.join(timeout=3)
    result["gpu_samples"] = samples
    result["peak_sampled_system_ram_mib"] = max(ram_samples, default=None)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", choices=("qwen2.5:7b", "qwen2.5:3b"), default="qwen2.5:7b")
    parser.add_argument("--context-length", type=int, default=4096)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--runs", type=int, default=2, help="Sequential repetitions per workload")
    parser.add_argument("--case", choices=[case[0] for case in CASES], help="Repeat just one workload")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if (
        url.scheme not in {"http", "https"}
        or url.hostname not in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
        or url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}
    ):
        parser.error("base URL must point to a local Ollama host")
    if args.runs < 1 or args.context_length < 1 or args.timeout <= 0:
        parser.error("runs, context length, and timeout must be positive")

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
        "model": args.model, "context_length": args.context_length, "temperature": 0, "runs": [],
        "gpu_before": gpu_sample(), "system_ram_before": system_ram_sample() or "NOT MEASURED",
    }
    with httpx.Client(base_url=args.base_url, timeout=5, trust_env=False) as client:
        try:
            report["ollama_version"] = client.get("/api/version").raise_for_status().json().get("version")
            installed = client.get("/api/tags").raise_for_status().json()["models"]
            if not any(model["name"] == args.model for model in installed):
                raise ValueError("Configured model is missing from the local Ollama cache")
            for case, prompt, schema in CASES:
                if args.case and case != args.case:
                    continue
                for _ in range(args.runs):
                    loaded = client.get("/api/ps").raise_for_status().json()["models"]
                    load_state = "warm" if any(model["name"] == args.model for model in loaded) else "cold"
                    report["runs"].append(perform_case(client, args, case, prompt, schema, load_state))
            active = client.get("/api/ps").raise_for_status().json()["models"]
            report["model_allocation"] = [
                {key: model.get(key) for key in ("name", "size", "size_vram", "context_length")}
                for model in active if model["name"] == args.model
            ]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            report["error"] = str(exc)
    runs = report["runs"]
    report["timeouts"] = sum(run["timeout"] for run in runs)
    report["passed"] = bool(runs) and "error" not in report and all(run["valid"] for run in runs)
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
