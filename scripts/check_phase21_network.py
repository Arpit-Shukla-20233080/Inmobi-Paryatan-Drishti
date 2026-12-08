"""Observe the isolated native runtime during a benign evidence lookup."""
from collections import Counter
from inspect import getsource
import ipaddress
import json
from pathlib import Path
from secrets import token_urlsafe
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

from check_business_api import Settings, clone, http_server, snapshot
from check_phase21_workflow import ask
from app.mcp import client as mcp


def install_loopback_audit(log_file):
    import ipaddress
    import sys

    def audit(event, args):
        if event == "socket.getaddrinfo":
            host = args[0]
            if host is None:
                return
        elif event == "socket.connect" and isinstance(args[1], tuple):
            host = args[1][0]
        else:
            return
        try:
            local = host == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        with open(log_file, "a", encoding="utf-8") as log:
            log.write(event + (" loopback\n" if local else " blocked\n"))
        if not local:
            raise PermissionError("External networking disabled for this verification process")

    sys.addaudithook(audit)
    with open(log_file, "a", encoding="utf-8") as log:
        log.write("audit installed\n")


def sample_ollama(stop, counts):
    while not stop.is_set():
        output = subprocess.check_output(["netstat.exe", "-ano"], text=True, errors="replace")
        tcp = [fields for line in output.splitlines()
               if len(fields := line.split()) == 5 and fields[0] == "TCP"]
        owners = {pid for _, endpoint, _, state, pid in tcp
                  if endpoint == "127.0.0.1:11435" and state == "LISTENING"}
        counts["polls"] += 1
        if owners:
            counts["polls_with_listener"] += 1
        for _, _, remote, state, pid in tcp:
            if pid in owners and state not in {"LISTENING", "TIME_WAIT"}:
                host = remote.rsplit(":", 1)[0].strip("[]")
                counts["loopback_rows" if ipaddress.ip_address(host).is_loopback else "other_rows"] += 1
        stop.wait(0.5)


def main():
    original = Settings()
    baseline = snapshot(original)
    output = original.storage_directories[0] / "benchmarks"
    with TemporaryDirectory(dir=output, prefix="phase21.1-network-",ignore_cleanup_errors=True) as temporary:
        folder = Path(temporary)
        settings = clone(original, folder, token_urlsafe())
        assert settings.storage_directories[:4] == tuple(folder / name for name in ("", "vector_index", "documents", "reports"))
        assert Path(settings.sqlite_url.database) == folder / "data.db"

        parent_log, mcp_log = folder / "api.log", folder / "mcp.log"
        hook = folder / "sitecustomize.py"
        hook.write_text(getsource(install_loopback_audit) + f"\ninstall_loopback_audit({str(mcp_log)!r})\n", encoding="utf-8")
        snapshots = folder / "mcp-snapshots"
        snapshots.mkdir()
        local_server = mcp.local_server

        def instrumented_server(config):
            params = local_server(config)
            environment = {**params.env, "PYTHONPATH":str(folder)}
            environment.update({key:str(snapshots) for key in ("TMP", "TEMP", "TMPDIR")})
            return params.model_copy(update={"env":environment})

        install_loopback_audit(parent_log)
        counts = Counter()
        stop = Event()
        poller = Thread(target=sample_ollama, args=(stop, counts), daemon=True)
        poller.start()
        try:
            with patch.object(mcp,"local_server",instrumented_server), http_server(settings) as (client,_):
                warm = client.post("/assistant/warmup",timeout=300)
                warm.raise_for_status()
                readiness = warm.json()["data"]
                private_vector_db = any(snapshots.glob("paryatan-mcp-index-*/chroma.sqlite3"))
                answer = ask(client,"Explain VAR-07-M2 using the original inspection page and register.",folder/"data.db")
        finally:
            stop.set()
            poller.join(5)

        evidence = {
            "api_python_network_events":dict(Counter(parent_log.read_text().splitlines())),
            "mcp_python_network_events":dict(Counter(mcp_log.read_text().splitlines())) if mcp_log.exists() else {},
            "ollama_listener_tcp_samples":dict(counts),
            "ollama_native_runner":"outside sampler scope",
            "os_network_blocking":False,
            "readiness":readiness,
            "private_mcp_vector_snapshot_observed":private_vector_db,
            "answer":answer,
            "original_unchanged":baseline==snapshot(original),
        }
        (output/"phase21.1-network.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
        print(json.dumps(evidence))
        assert evidence["original_unchanged"] and answer["database_unchanged"]
        assert evidence["mcp_python_network_events"].get("audit installed")
        assert private_vector_db and readiness["bge_ready"]
        assert readiness["qwen_ready"] and answer["method"]=="local_qwen_extractive"
        assert answer["policy"]=="local-evidence/1" and answer["validation"]=="PASSED"
        assert counts["polls_with_listener"] and counts["loopback_rows"] and counts["other_rows"]==0


if __name__ == "__main__":
    main()
