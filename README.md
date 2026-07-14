# VRP Parameters UI

A Streamlit dashboard for reviewing and editing configuration used by a vehicle-routing workflow. Parameters can be defined at region level and selectively overridden for individual hubs. Each saved change is added to an audit history.

This repository is a public-safe version of the project. It runs with fictional data in a local JSON file and does not include customer records, production credentials, database schemas, internal service names, or company branding.

## Features

- Region-level routing defaults
- Hub-specific parameter overrides
- Input ranges and descriptions for each setting
- Change history with CSV export
- JSON snapshot export
- Local demo storage with one-click reset
- Docker setup for a reproducible local run

## Run locally

Python 3.11 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate
pip install .
streamlit run vrp_ui/main.py
```

Open `http://localhost:8501`.

## Run with Docker

```bash
docker compose up --build
```

The `data` directory is mounted into the container, so edits made through the UI remain available after a restart. Use the **Reset demo data** button to restore the original example.

## Project structure

```text
vrp_ui/
  main.py          Streamlit interface
  models.py        Validated data models
  repository.py    Local JSON persistence and audit events
data/
  demo_store.json
  demo_store.seed.json
  parameter_definitions.json
```

## Data model

A region contains its default parameters and a list of hubs. A hub stores only the values that differ from the region defaults. The UI calculates the effective hub configuration by applying those overrides to the region configuration.

The sample IDs, names, values, and history are fictional. The production data adapter and authentication layer are intentionally not part of this repository.
