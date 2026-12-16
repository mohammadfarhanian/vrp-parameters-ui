# VRP Parameters UI

[![Quality checks](https://github.com/mohammadfarhanian/vrp-parameters-ui/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/mohammadfarhanian/vrp-parameters-ui/actions/workflows/quality.yml)

A Python and Streamlit dashboard for reviewing, editing and exporting regional routing configurations and hub-specific overrides.

Routing workflows often need consistent defaults across a region while allowing individual depots to use different operating parameters. This application demonstrates how those settings can be managed centrally, validated before saving and tracked in local change history.

This is a sanitized, fictional demonstration of configuration management for a vehicle routing problem (VRP) workflow. It does **not** solve routing problems or generate optimized routes.

![Configuration overview](docs/images/overview.png)

## Features

- 29 configuration parameters grouped into travel modeling, service modeling, route limits and vehicle limits.
- Two fictional regions and four fictional hubs, with region defaults and explicit hub overrides.
- Repository-level validation of known keys, required values, finite numbers and configured ranges.
- Normal page scrolling with an always-visible save toolbar on editing tabs, a pending-change count and an explicit review dialog.
- Revision-aware saves and reset operations to reject outdated browser drafts.
- Synchronized JSON transactions, atomic replacement and local change history committed together with configuration updates.
- CSV history export with formula-like text neutralization and JSON snapshots containing effective hub settings.
- Reproducible Python dependencies, regression tests and a non-root Docker deployment.

## Demonstration

The seed dataset is fictional. In North Demo Region, the initial long-distance average speed is 9.5 m/s.

1. Open **Edit region**, change that speed to 12 m/s, then select **Review & save**. Review the proposed change and confirm it.
2. Open **Edit hub**, select Central Depot, enable the corresponding speed override and set it to 15 m/s. Review and confirm.
3. In **Overview**, select Central Depot under Hub details to see its effective parameters. Its explicit 15 m/s override takes precedence over the regional 12 m/s default.
4. Open **History** to inspect the two change events and download the CSV. Download a JSON snapshot from Overview.
5. Remove the hub override to restore inheritance of the regional 12 m/s value, or confirm **Reset demo data** to restore the complete seed and clear local history.

| Region editor | Hub override editor |
| --- | --- |
| ![Region editor](docs/images/region-editor.png) | ![Hub override editor](docs/images/hub-overrides.png) |

### Review before saving

![Configuration review dialog](docs/images/confirmation.png)

### Change history

![Configuration change history](docs/images/history.png)

## Configuration inheritance

The effective configuration for a hub is its region's complete set of parameters, with explicit hub overrides taking precedence:

```python
effective = {**region.parameters, **hub.overrides}
```

An explicit override is preserved even if its value equals the region default. Removing the override restores inheritance. Effective-hour metadata is displayed but does not schedule or automatically apply configurations.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit editors and review dialog] --> R[JSON repository]
    R --> V[Pydantic models and parameter validation]
    D[Immutable parameter definitions] --> V
    S[Immutable fictional seed] --> R
    R --> T[Filesystem lock and revision check]
    T --> J[(Runtime JSON: configuration and history)]
    J --> UI
    UI --> C[Effective configuration and export helpers]
    C --> E[JSON snapshot and CSV history]
```

The repository validates complete region configurations and partial hub overrides. Each successful update loads the latest store under an exclusive filesystem lock, checks the expected revision when provided, and writes the configuration and its history events together. A temporary file in the same directory is flushed and synchronized before atomic replacement. The UI captures the original snapshot revision and freezes the reviewed payload until confirmation.

## Run locally

Requirements: Linux, Python 3.12 (reference development version), and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/mohammadfarhanian/vrp-parameters-ui.git
cd vrp-parameters-ui
uv sync --locked --python 3.12
uv run --locked streamlit run vrp_ui/main.py --server.address=127.0.0.1 --server.headless=true --browser.gatherUsageStats=false
```

Open <http://127.0.0.1:8501>.

The runtime store defaults to `data/demo_store.json`, which is ignored by Git and automatically initialized from `data/demo_store.seed.json` when missing. To work with an isolated demo, run:

```bash
DEMO_DIR="$(mktemp -d)"
VRP_UI_DATA_FILE="$DEMO_DIR/demo_store.json" \
  uv run --locked streamlit run vrp_ui/main.py --server.address=127.0.0.1 --server.headless=true --browser.gatherUsageStats=false
```

Keep the demo directory if you want to preserve its configuration and history across restarts. Stop the server with Ctrl+C.

## Run with Docker

Requires Docker and Docker Compose.

```bash
docker compose up --build -d
docker compose ps
```

Open <http://127.0.0.1:8501>. The default host binding is local-only; set `VRP_UI_PORT` before starting Compose to choose a different host port. The container runs as a non-root user and uses a named volume for `/app/runtime`, separate from the immutable seed and parameter definitions.

Stop the deployment without deleting saved data:

```bash
docker compose down
```

Do not use `docker compose down -v` unless you intend to delete its saved configuration and history. Docker runtime data is separate from local host runtime data; existing host files are not automatically imported into the volume.

## Tests and quality checks

```bash
uv sync --locked --python 3.12
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m pytest -q
```

The verified suite at the final UI implementation checkpoint contains 101 tests covering validation, inheritance, persistence, synchronization, failed writes, revision conflicts, history, exports and Streamlit interactions. GitHub Actions runs the quality checks and builds the Docker image. See [verification notes](docs/verification.md) for the scope of recorded checks.

## Repository layout

```text
vrp_ui/
  main.py                 Streamlit interface and editing workflow
  models.py               Pydantic configuration and history models
  repository.py           Validation, locking and JSON persistence
  configuration.py        Effective parameters and exports
data/
  demo_store.seed.json    Fictional initial configuration
  parameter_definitions.json
tests/                   Regression and Streamlit interaction tests
docs/                    Screenshots and verification notes
.github/workflows/        CI configuration
```

## Limitations

- This is a local configuration management demo, not an optimization solver or a production routing service.
- There is no authentication or authorization. Editor names are user-supplied labels; history is not a tamper-proof compliance audit log.
- Filesystem locking uses Linux `fcntl` and supports cooperating repository instances on a single local filesystem. Native Windows and distributed storage are not supported.
- Revision checking is store-wide and can reject drafts after an unrelated update. Reloading or confirming a save discards other unsaved drafts; switching targets can also discard drafts.
- Atomic replacement improves write safety but is not a guarantee of full power-loss durability. The JSON store and history are intended for small datasets.
- CSV export neutralizes common formula-like text; this does not guarantee protection against every spreadsheet application's interpretation.
- The dependency lockfile pins Python packages, but the Docker base image is not pinned by digest.

The public repository deliberately omits production integrations and customer infrastructure.
