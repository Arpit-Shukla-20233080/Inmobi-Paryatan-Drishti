"""Check a cached BGE-small model with generic English text and CPU inference."""

import argparse
import ctypes
import json
import os
import sys
from pathlib import Path
from time import perf_counter

MODEL = "BAAI/bge-small-en-v1.5"
ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "config.json", "config_sentence_transformers.json", "modules.json", "sentence_bert_config.json",
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "vocab.txt",
    "model.safetensors", "1_Pooling/config.json",
]
SENTENCES = [
    "Paper boats drift across the pond.", "The workshop closes at six.",
    "Blue tiles arrived on Monday.", "Rain is expected this afternoon.",
]


def peak_memory_mib() -> float | None:
    if sys.platform.startswith("linux"):
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    if sys.platform != "win32":
        return None

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32), ("page_faults", ctypes.c_uint32),
            ("peak_working_set", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
            ("quota_peak_paged_pool", ctypes.c_size_t), ("quota_paged_pool", ctypes.c_size_t),
            ("quota_peak_nonpaged_pool", ctypes.c_size_t), ("quota_nonpaged_pool", ctypes.c_size_t),
            ("pagefile", ctypes.c_size_t), ("peak_pagefile", ctypes.c_size_t),
        ]

    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = ctypes.c_void_p
    info = ctypes.windll.psapi.GetProcessMemoryInfo
    info.argtypes = [ctypes.c_void_p, ctypes.POINTER(ProcessMemoryCounters), ctypes.c_uint32]
    counters = ProcessMemoryCounters(size=ctypes.sizeof(ProcessMemoryCounters))
    if info(process(), ctypes.byref(counters), counters.size):
        return round(counters.peak_working_set / 2**20, 1)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "storage/model_cache/huggingface")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--download", action="store_true", help="Fetch only the approved public model files")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("batch size must be positive")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if not args.download:
        os.environ["HF_HUB_OFFLINE"] = "1"

    from huggingface_hub import snapshot_download

    snapshot = Path(snapshot_download(
        repo_id=MODEL, cache_dir=args.cache, allow_patterns=FILES, local_files_only=not args.download,
    ))
    if args.download:
        print(f"Cached {MODEL} revision {snapshot.name}")
        return 0

    from sentence_transformers import SentenceTransformer
    import torch

    start = perf_counter()
    model = SentenceTransformer(
        str(snapshot), device="cpu", local_files_only=True, trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    load_seconds = perf_counter() - start
    start = perf_counter()
    vectors = model.encode(SENTENCES, batch_size=args.batch_size, normalize_embeddings=True)
    embedding_seconds = perf_counter() - start
    report = {
        "model": MODEL, "revision": snapshot.name, "device": str(model.device), "torch": torch.__version__,
        "dimension": int(vectors.shape[1]), "sentences": len(SENTENCES),
        "configured_batch_size": args.batch_size, "actual_batch_size": min(len(SENTENCES), args.batch_size),
        "load_seconds": round(load_seconds, 4), "embedding_seconds": round(embedding_seconds, 4),
        "offline_load": True, "peak_process_memory_mib": peak_memory_mib(),
    }
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if vectors.shape == (len(SENTENCES), 384) else 1


if __name__ == "__main__":
    raise SystemExit(main())
