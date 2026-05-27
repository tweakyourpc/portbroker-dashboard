#!/usr/bin/env python3
"""HTTP dashboard for the portbroker reservation registry."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SERVICE = "portbroker-dashboard"
VERSION = "1.0.0"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PROTO = "tcp"
STARTED_AT = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
DASHBOARD_PATH = Path(__file__).with_name("dashboard.html")


class DashboardError(Exception):
    """Expected error while reading registry or detecting listeners."""


@dataclass(frozen=True)
class Listener:
    proto: str
    host: str
    port: int
    process_name: str | None
    pid: int | None

    def label(self) -> str:
        name = self.process_name or "unknown"
        return f"{name}(pid={self.pid})" if self.pid is not None else name


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def registry_path() -> Path:
    override = os.environ.get("PORTBROKER_REGISTRY")
    if override:
        return Path(override).expanduser()
    config_dir = os.environ.get("PORTBROKER_CONFIG_DIR")
    if config_dir:
        return Path(config_dir).expanduser() / "ports.json"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config).expanduser() / "portbroker" / "ports.json"
    return Path.home() / ".config" / "portbroker" / "ports.json"


def parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off", ""}:
            return False
    return default


def read_entries() -> dict[str, dict[str, Any]]:
    path = registry_path()
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
            try:
                data = json.load(handle)
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except json.JSONDecodeError as exc:
        raise DashboardError(f"Registry is not valid JSON: {exc.msg}.") from exc
    except OSError as exc:
        raise DashboardError(f"Cannot read registry: {exc}.") from exc

    if not isinstance(data, dict):
        raise DashboardError("Registry must contain a JSON object.")
    raw_entries = data.get("entries", data)
    if not isinstance(raw_entries, dict):
        raise DashboardError("Registry field 'entries' must be an object.")

    entries: dict[str, dict[str, Any]] = {}
    seen: set[tuple[str, int]] = set()
    for key, raw in raw_entries.items():
        if not isinstance(raw, dict):
            continue
        name = str(key)
        try:
            port = int(raw.get("port"))
        except (TypeError, ValueError):
            continue
        proto = str(raw.get("proto", DEFAULT_PROTO)).lower()
        if not 1 <= port <= 65535 or proto not in {"tcp", "udp"}:
            continue
        endpoint = (proto, port)
        if endpoint in seen:
            continue
        seen.add(endpoint)
        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        entries[name] = {
            "name": name,
            "port": port,
            "host": str(raw.get("host", DEFAULT_HOST)),
            "proto": proto,
            "persistent": parse_bool(raw.get("persistent")),
            "cwd": str(raw.get("cwd", "") or ""),
            "cmd": str(raw.get("cmd", "") or ""),
            "createdAt": str(raw.get("createdAt", "") or ""),
            "updatedAt": str(raw.get("updatedAt", "") or ""),
            "meta": meta,
        }
    return entries


def parse_endpoint(value: str) -> tuple[str, int] | None:
    value = value.strip()
    if value.startswith("["):
        boundary = value.rfind("]:")
        if boundary == -1:
            return None
        host, port_text = value[1:boundary], value[boundary + 2 :]
    else:
        if ":" not in value:
            return None
        host, port_text = value.rsplit(":", 1)
    if not port_text.isdigit():
        return None
    return host, int(port_text)


def listeners_from_ss(proto: str) -> list[Listener]:
    command = ["ss", "-H", "-l", "-n", "-p", "-t" if proto == "tcp" else "-u"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0 and not result.stdout.strip():
        raise DashboardError(f"`ss` failed: {result.stderr.strip() or result.returncode}.")

    listeners: list[Listener] = []
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 5)
        if len(parts) < 5:
            continue
        endpoint = parse_endpoint(parts[3])
        if endpoint is None:
            continue
        host, port = endpoint
        process_text = parts[5] if len(parts) > 5 else ""
        processes = re.findall(r'"([^"]+)"(?:,pid=(\d+))?', process_text)
        if not processes:
            listeners.append(Listener(proto, host, port, None, None))
            continue
        for process_name, pid_text in processes:
            listeners.append(
                Listener(proto, host, port, process_name, int(pid_text) if pid_text else None)
            )
    return listeners


def listeners_from_lsof_tcp() -> list[Listener]:
    result = subprocess.run(
        ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in {0, 1}:
        raise DashboardError(f"`lsof` failed: {result.stderr.strip() or result.returncode}.")
    listeners: list[Listener] = []
    for line in result.stdout.splitlines()[1:]:
        parts = line.split(None, 8)
        if len(parts) < 9:
            continue
        match = re.search(r"(.+):(\d+)\s+\(LISTEN\)$", parts[8])
        if not match:
            continue
        host = match.group(1).removeprefix("[").removesuffix("]")
        pid = int(parts[1]) if parts[1].isdigit() else None
        listeners.append(Listener("tcp", host, int(match.group(2)), parts[0], pid))
    return listeners


def listeners_for_proto(proto: str) -> list[Listener]:
    if shutil.which("ss"):
        try:
            return listeners_from_ss(proto)
        except DashboardError:
            if proto == "tcp" and shutil.which("lsof"):
                return listeners_from_lsof_tcp()
            raise
    if proto == "tcp" and shutil.which("lsof"):
        return listeners_from_lsof_tcp()
    raise DashboardError("Cannot inspect listeners: install `ss` or `lsof`.")


def listeners_by_endpoint(entries: dict[str, dict[str, Any]]) -> tuple[dict[tuple[str, int], list[Listener]], str | None]:
    listeners: dict[tuple[str, int], list[Listener]] = {}
    try:
        for proto in sorted({entry["proto"] for entry in entries.values()}):
            for listener in listeners_for_proto(proto):
                listeners.setdefault((proto, listener.port), []).append(listener)
    except DashboardError as exc:
        return {}, str(exc)
    return listeners, None


def dashboard_snapshot() -> dict[str, Any]:
    entries = read_entries()
    listener_map, listener_error = listeners_by_endpoint(entries)
    any_groups = any(entry["meta"].get("group") for entry in entries.values())
    buckets: dict[str, list[dict[str, Any]]] = {}
    active = 0
    reserved = 0
    persistent = 0

    for entry in sorted(entries.values(), key=lambda item: item["name"].lower()):
        listeners = listener_map.get((entry["proto"], entry["port"]), [])
        lifecycle = str(entry["meta"].get("lifecycle", "") or "").lower()
        if listener_error:
            status = "unknown"
        elif lifecycle == "retired":
            status = "retired"
        elif listeners:
            status = "active"
            active += 1
        else:
            status = "reserved"
            reserved += 1
        if entry["persistent"]:
            persistent += 1
        item = dict(entry)
        item.update(
            {
                "status": status,
                "lastSeenPid": next((listener.pid for listener in listeners if listener.pid is not None), None),
                "listeners": sorted({listener.label() for listener in listeners}),
            }
        )
        key = str(entry["meta"].get("group") or ("ungrouped" if any_groups else "default"))
        buckets.setdefault(key, []).append(item)

    groups = []
    for key in sorted(buckets, key=lambda value: (value == "ungrouped", value.lower())):
        label = "Services" if key == "default" else ("Ungrouped" if key == "ungrouped" else key.replace("-", " ").replace("_", " ").title())
        groups.append({"key": key, "label": label, "defaultExpanded": True, "items": buckets[key]})

    return {
        "service": SERVICE,
        "version": VERSION,
        "checkedAt": now_iso(),
        "registryPath": str(registry_path()),
        "listenerError": listener_error,
        "summary": {
            "total": len(entries),
            "active": active,
            "reserved": reserved,
            "persistent": persistent,
        },
        "groups": groups,
    }


def broker_port() -> int:
    broker = shutil.which("portbroker")
    if not broker:
        raise DashboardError("portbroker is required. Pass --port only after reserving it with portbroker.")
    for command in (
        [broker, "get", "--name", SERVICE],
        [broker, "alloc", "--name", SERVICE, "--persistent"],
    ):
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0 and result.stdout.strip().isdigit():
            return int(result.stdout.strip())
    raise DashboardError("Unable to resolve a portbroker reservation for portbroker-dashboard.")


class DashboardHandler(BaseHTTPRequestHandler):
    server: "DashboardServer"

    def log_message(self, format: str, *args: Any) -> None:
        if self.server.verbose:
            super().log_message(format, *args)

    def send_json(self, body: dict[str, Any], status: int = 200) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            try:
                payload = DASHBOARD_PATH.read_bytes()
            except OSError as exc:
                self.send_json({"error": f"Cannot load dashboard: {exc}."}, status=500)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/ports":
            try:
                self.send_json(dashboard_snapshot())
            except DashboardError as exc:
                self.send_json({"error": str(exc)}, status=500)
            return
        if path == "/whoami":
            self.send_json(
                {
                    "service": SERVICE,
                    "version": VERSION,
                    "pid": os.getpid(),
                    "startedAt": STARTED_AT,
                    "host": self.server.server_address[0],
                    "port": self.server.server_address[1],
                }
            )
            return
        if path == "/api/health":
            self.send_json({"status": "healthy"})
            return
        self.send_json({"error": "Not found."}, status=404)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        match = re.fullmatch(r"/api/kill/(\d+)", path)
        if not match:
            self.send_json({"success": False, "message": "Not found."}, status=404)
            return
        pid = int(match.group(1))
        try:
            entries = read_entries()
            listener_map, listener_error = listeners_by_endpoint(entries)
        except DashboardError as exc:
            self.send_json({"success": False, "message": str(exc)}, status=500)
            return
        if listener_error:
            self.send_json({"success": False, "message": listener_error}, status=500)
            return
        allowed_pids = {
            listener.pid
            for entry in entries.values()
            for listener in listener_map.get((entry["proto"], entry["port"]), [])
            if listener.pid is not None
        }
        if pid not in allowed_pids:
            self.send_json(
                {"success": False, "message": f"PID {pid} is not an active portbroker listener."},
                status=403,
            )
            return
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            self.send_json({"success": False, "message": f"Process {pid} no longer exists."}, status=404)
            return
        except PermissionError:
            self.send_json({"success": False, "message": f"Permission denied for PID {pid}."}, status=403)
            return
        except OSError as exc:
            self.send_json({"success": False, "message": str(exc)}, status=500)
            return
        self.send_json({"success": True, "message": f"Sent SIGTERM to PID {pid}."})


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], verbose: bool) -> None:
        self.verbose = verbose
        super().__init__(address, DashboardHandler)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the portbroker web dashboard.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind host (default: 0.0.0.0).")
    parser.add_argument("--port", type=int, help="Reserved port; default resolves portbroker-dashboard through portbroker.")
    parser.add_argument("--verbose", action="store_true", help="Enable HTTP access logs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        port = args.port if args.port is not None else broker_port()
        if not 1 <= port <= 65535:
            raise DashboardError("Port must be between 1 and 65535.")
        server = DashboardServer((args.host, port), args.verbose)
    except (DashboardError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{SERVICE} {VERSION} listening on http://{args.host}:{port}", flush=True)
    print(f"registry: {registry_path()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
