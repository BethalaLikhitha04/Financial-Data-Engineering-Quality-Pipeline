# Financial Data Engineering & Quality Pipeline

An end-to-end portfolio project for ingesting daily financial market data, validating it, and loading trusted records into PostgreSQL. The planned stack is Python, Pandas, NumPy, SQL, PostgreSQL, FastAPI, Pytest, and GitHub Actions.

> **Project status:** Phases 1–3 are complete: project foundation and CSV ingestion with basic input validation are implemented. The public-provider interface is defined, but no live market-data API is integrated. Transformation, quality reporting, database operations, API endpoints, and CI are still pending.

## Architecture

The initial version will work with daily OHLCV bars (open, high, low, close, and volume) for one or more ticker symbols. CSV and public-data API inputs will sit behind the same ingestion boundary so that the transformation and validation steps do not depend on a particular provider.

```text
CSV / public market-data API
             |
             v
      Source adapters
             |
             v
   Normalize column names/types
             |
             v
 Transform and validate records -----> Quarantine/reject details
             |                          |
      valid records                    +----> Quality report
             |                          +----> Structured run logs
             v
 PostgreSQL (transactional upsert)
             ^
             |
 FastAPI: trigger a run, check health, inspect run results
```

### Data and quality boundaries

- **Input:** Daily observations keyed by ticker and trading date. A local sample CSV will make tests deterministic; a public API adapter can be configured without committing credentials.
- **Transform:** Normalize expected column names, parse dates, coerce numeric fields, and produce a consistent internal schema.
- **Validate:** Report missing required values, duplicate ticker/date keys, unparseable or invalid dates, non-finite numbers, non-positive prices, negative volume, and inconsistent OHLC relationships (`high` must be at least every other price and `low` must be no greater than every other price).
- **Load:** Only valid records are eligible for a PostgreSQL transaction. A unique ticker/date key and upsert behavior are planned so rerunning the same input does not create duplicate observations.
- **Observe:** Each run should record its status, timestamps, input summary, row counts, validation findings, and errors. Reports should distinguish rejected rows from pipeline failures.
- **API:** FastAPI will provide a health endpoint, a way to trigger a pipeline run, and a way to retrieve a run's status and quality summary. It will call the same pipeline service used outside the API.
- **Secrets:** Database credentials and any provider token will come from environment configuration. Only variable names and safe local defaults belong in `.env.example`; real credentials must never be committed.

## Proposed repository structure

```text
.
├── .github/
│   └── workflows/
│       └── tests.yml              # Run lint/type checks and pytest on pushes and PRs
├── data/
│   └── sample/                    # Small synthetic CSV fixture for repeatable tests
├── migrations/                    # Versioned PostgreSQL schema changes
├── src/
│   └── financial_pipeline/
│       ├── __init__.py
│       ├── api/
│       │   └── main.py            # FastAPI app and HTTP endpoints
│       ├── config.py              # Typed environment-based settings
│       ├── ingestion/
│       │   ├── base.py            # Provider contract, errors, and result metadata
│       │   ├── csv_provider.py    # Raw CSV input adapter
│       │   └── service.py         # Ingestion and basic input validation
│       ├── transformation.py      # Pandas normalization and type conversion
│       ├── quality.py             # Data-quality rules and findings
│       ├── reporting.py           # Run summaries and quality report output
│       ├── repository.py          # PostgreSQL persistence and upsert operations
│       ├── pipeline.py            # Orchestrate ingest, transform, validate, and load
│       └── logging_config.py      # Consistent structured pipeline logging
├── tests/
│   ├── unit/                      # Transformation, validation, and report tests
│   └── integration/               # Database/API behavior with controlled dependencies
├── .env.example                   # Documented settings only; no real secrets
├── .gitignore
├── pyproject.toml                 # Package metadata and development dependencies
└── README.md
```

## Implementation phases

1. **Architecture and structure** — document responsibilities, data flow, and the proposed layout. *(Complete.)*
2. **Project foundation** — create the Python package, settings, dependency/test configuration, sample fixture, and safe local setup guidance. *(Complete.)*
3. **Ingestion** — provide CSV ingestion, a provider contract, raw-value preservation, metadata, and basic schema/type checks. *(Complete; no live API adapter.)*
4. **Quality rules and reporting** — implement validations, rejected-row details, and focused unit tests.
5. **PostgreSQL persistence** — add schema migrations, transactional idempotent loading, and integration tests.
6. **FastAPI and run observability** — expose health/run endpoints and persist or return execution summaries and logs.
7. **Continuous integration and documentation** — run automated checks in GitHub Actions and document local execution.

CSV ingestion reads field values as strings and validates required OHLCV columns and basic types without normalizing the returned raw dataframe. Additional source columns are retained. Empty or malformed files, missing columns, and invalid required-field types raise an explicit `IngestionError`; metadata records source name, UTC ingestion time, and record count.

The `DataProvider` protocol allows another source to be added later. This phase does not connect to a live provider, transform or clean the records, apply financial business rules, persist data, or expose an API. Those capabilities remain for later phases.
