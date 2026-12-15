# Financial Data Engineering & Quality Pipeline

An end-to-end portfolio project for ingesting daily OHLCV market data, preserving source values, cleaning and validating records, storing accepted observations in PostgreSQL, and exposing pipeline operations through FastAPI.

> **Project status:** Phases 1–9 are implemented and locally verified. GitHub Actions is configured to run the same checks on pushes and pull requests. The current source adapter reads the bundled CSV fixture; no live financial-data API has been integrated.

## Architecture and data flow

```text
Configured CSV
    |
    v
CSV provider --> immutable raw input + source metadata
    |
    v
Pandas/NumPy transformation
    |                         \
    |                          +--> parse/missing/type rejections
    v
Financial quality validation
    |                         \
    |                          +--> rejected records with reasons
    v
SQLAlchemy transaction
    +--> market_data (unique symbol/trade_date; idempotent upsert)
    +--> ingestion_runs
    +--> quality_reports and rejected_records
    |
    v
FastAPI routes and CLI summaries
```

Ingestion, transformation, validation, persistence, orchestration, and HTTP routes are separate modules. The `DataProvider` protocol is the extension point for a future public API adapter; it does not imply that one is currently connected.

### Data handling rules

- CSV cell values are read as strings and kept in the raw DataFrame. Transformation works on a copy; original input columns and values are not normalized in place.
- Headers are normalized to lowercase underscore names; `ticker`, `trade_date`, and `trading_date` map to `symbol` and `date`. OHLCV fields are converted to dates, floating-point prices, and integer volume.
- Rows that cannot be parsed or contain missing required values are separated into transformation rejections. They are never silently dropped.
- Financial validation rejects invalid ticker formats, non-positive prices, negative or fractional volume, inconsistent high/low values, open/close prices outside the daily range, and duplicate symbol/date keys.
- For duplicate keys within a batch, the first row that passes all other validation is kept; later rows for that key are rejected with `duplicate_ticker_date`. A bad earlier row does not block a later valid row.
- Only quality-approved records are persisted. PostgreSQL and SQLite use an atomic upsert on the unique symbol/date key. A failed data/report transaction is rolled back, and the run is marked failed in a separate transaction when possible.
- A run with rejected input is reported as `completed_with_rejections`; it is not represented as a clean success.

## Project structure

```text
.
├── .github/workflows/tests.yml
├── data/sample/market_data.csv
├── src/financial_pipeline/
│   ├── api/
│   │   ├── dependencies.py
│   │   ├── main.py
│   │   ├── routes.py
│   │   └── schemas.py
│   ├── ingestion/
│   │   ├── base.py
│   │   ├── csv_provider.py
│   │   └── service.py
│   ├── cli.py
│   ├── config.py
│   ├── database.py
│   ├── logging_config.py
│   ├── models.py
│   ├── pipeline.py
│   ├── quality.py
│   ├── repository.py
│   └── transformation.py
├── tests/
│   ├── integration/
│   │   ├── test_api.py
│   │   ├── test_pipeline.py
│   │   └── test_repository.py
│   ├── unit/
│   └── conftest.py
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

## Local setup

Requirements: Python 3.12+ and PostgreSQL for a local application run. Unit and integration tests use isolated SQLite databases and do not require a PostgreSQL service or network access.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `DATABASE_URL` in the untracked `.env` file to a local SQLAlchemy PostgreSQL URL using the `postgresql+psycopg` driver. Set `CSV_SOURCE_PATH` to the input CSV; by default it points to the synthetic bundled fixture. Do not commit `.env`, passwords, API keys, or production credentials.

The application creates missing tables from the SQLAlchemy models when initialized. Create a local database with your existing PostgreSQL role, for example:

```bash
createdb financial_data
```

Set `DATABASE_URL` in `.env` to a local URL in the form `postgresql+psycopg://<your-user>:<your-local-password>@localhost:5432/financial_data`. Use a local secret and keep it out of version control.

### Run the pipeline

From the repository root with the virtual environment active:

```bash
PYTHONPATH=src python -m financial_pipeline.cli
```

The command prints a JSON run summary and exits nonzero when configuration, ingestion, validation setup, or persistence fails.

### Run the API

```bash
PYTHONPATH=src python -m uvicorn financial_pipeline.api.main:app --reload
```

The API requires a configured database. Interactive Swagger documentation is available at `http://127.0.0.1:8000/docs`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Check application database readiness |
| `POST` | `/pipeline/run` | Run the configured CSV pipeline synchronously |
| `GET` | `/pipeline/status` | Read the latest run; optional `run_id` selects a run |
| `GET` | `/quality/report` | Read the latest quality report and rejected rows; optional `run_id` selects a run |
| `GET` | `/market-data` | Read validated records; supports `symbol`, `limit` (1–1000), and `offset` |

Example:

```bash
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/pipeline/run
curl "http://127.0.0.1:8000/pipeline/status"
curl "http://127.0.0.1:8000/quality/report"
curl "http://127.0.0.1:8000/market-data?symbol=AAPL&limit=20"
```

The run endpoint responds after the synchronous pipeline completes. Invalid CSV/configuration produces an error response and, when run initialization succeeded, a persisted failed run status. Rejected rows are included in quality reports.

## Tests and CI

Run the automated suite and basic consistency checks locally:

```bash
python -m pytest -q
python -m compileall -q src tests
python -m pip check
```

GitHub Actions runs those checks on pushes to `main`, pull requests, and manual dispatch. Tests use synthetic inputs, temporary files, and SQLite; they do not call a live market-data API.

## Known limitations

- Only CSV ingestion is implemented. No live market-data provider, API key, or external data service is configured.
- The database integration uses SQLAlchemy's PostgreSQL and SQLite dialects. Automated database tests run against SQLite; a PostgreSQL server was not part of local verification.
- Tables are initialized with `Base.metadata.create_all`; this portfolio version does not include a versioned migration system.
- API pipeline runs are synchronous and intended for small portfolio-sized input files, not long-running production workloads.
- The project has no authentication, authorization, scheduling, or deployment configuration.
- Prices are transformed to floating-point values before persistence; database columns use fixed-precision numeric storage.
