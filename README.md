# portbroker-dashboard

A live web dashboard for portbroker -- see every reserved port, what's running, and kill processes in one click.

## Overview

`portbroker-dashboard` is a zero-dependency Python web server and browser dashboard for the named reservations managed by [portbroker](https://github.com/tweakyourpc/portbroker). It reads the registry on each refresh, detects listening processes with `ss` or `lsof`, and serves an operational view of assigned ports.

The Kill action is guarded: the API sends `SIGTERM` only when the requested PID is currently listening on an endpoint reserved in the portbroker registry.

## Screenshot

![portbroker-dashboard dark-mode dashboard](docs/marketing.png)

## Requirements

- Python 3.11 or later
- [portbroker](https://github.com/tweakyourpc/portbroker), installed and available on `PATH`
- Linux `ss`, or `lsof` as the TCP listener fallback

## Installation

Install from a checkout:

```bash
chmod +x install.sh
./install.sh
```

Or install directly from GitHub:

```bash
curl -fsSL https://raw.githubusercontent.com/tweakyourpc/portbroker-dashboard/main/install.sh | sh
```

The installer places `server.py` and `dashboard.html` in `${XDG_DATA_HOME:-$HOME/.local/share}/portbroker-dashboard`.

## Usage

From a checkout:

```bash
PORT="$(portbroker get --name portbroker-dashboard 2>/dev/null || portbroker alloc --name portbroker-dashboard --persistent)"
python server.py --host 0.0.0.0 --port "$PORT"
```

When `--port` is omitted, `server.py` resolves that same `portbroker-dashboard` reservation automatically. Use the assigned value in your browser:

```text
http://HOST:$PORT/
```

Set `PORTBROKER_REGISTRY=/path/to/ports.json` to use an alternate registry.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Serve the dashboard UI |
| `GET` | `/api/ports` | Return reservations and current listener status |
| `GET` | `/api/health` | Return a health response |
| `GET` | `/whoami` | Return service identity and bind details |
| `POST` | `/api/kill/<pid>` | Send `SIGTERM` to a currently verified reserved listener |

## How it pairs with portbroker

The dashboard does not allocate application ports or replace the portbroker CLI. Services continue to reserve their ports through portbroker:

```bash
PORT="$(portbroker get --name my-service 2>/dev/null || portbroker alloc --name my-service --persistent)"
python -m my_service --host 0.0.0.0 --port "$PORT"
```

The dashboard reads that registry with a shared file lock and correlates its TCP and UDP entries with active listeners.

## License

MIT. See [LICENSE](LICENSE).
