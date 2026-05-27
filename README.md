# portbroker-dashboard (archived)

This standalone dashboard has moved into [portbroker](https://github.com/tweakyourpc/portbroker). The unified repository now ships the port registry CLI, the polished dashboard, the one-line installer, and coding-agent setup together.

## Install the unified bundle

```bash
curl -fsSL https://raw.githubusercontent.com/tweakyourpc/portbroker/main/install.sh | sh
```

## Start the dashboard

```bash
PORT="$(portbroker get --name portbroker-dashboard 2>/dev/null || portbroker alloc --name portbroker-dashboard --persistent)"
portbroker web --host 0.0.0.0 --port "$PORT" --persistent
```

This repository is retained as a migration pointer only. New changes and issue reports belong in [tweakyourpc/portbroker](https://github.com/tweakyourpc/portbroker).
