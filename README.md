# Novel

Shared Python pipeline for Thai novel translation and a Next.js reader, [MoonRead](MoonRead/README.md).
The checked-in reader snapshot works without fetching source chapters or calling a provider.

## Setup

Use Git, Python 3.11+ (CI: 3.14) in a virtual environment and Node 24 with npm.
From the repository root:

```sh
python -m pip install -e .
npm --prefix MoonRead ci --ignore-scripts --no-audit --no-fund
python scripts/verify.py
```

After pulling the change that replaced the old engine, run `pip install -e .` again so that the `novel-pipeline` command points at `novel_engine`. Without installing, `python3 -m novel_engine` run from the repository root takes the same arguments.

Verify checks tracked text, Python pipeline tests, reader snapshot and incident evidence, generation regressions and lint. Existing paths in historical reports/research are accepted only for the exact recorded set of names and LF-normalized contents.

## Run locally

```sh
novel-pipeline --help
python scripts/workspace_health.py status
npm --prefix MoonRead run dev -- --hostname 127.0.0.1
```

Open http://127.0.0.1:3000. For the slower production build and local browser tests, install Chromium once with `(cd MoonRead && npx playwright install chromium)`, then run `python scripts/verify.py --reader`.

See [working rules](AGENTS.md) and the [operator guide](NOVEL_OPERATOR_GUIDE.md) before running translations or publishing. Local source, run logs and final outputs are not part of a clean checkout; do not regenerate the snapshot from missing inputs.
