from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from financial_pipeline.api.main import create_app
from financial_pipeline.config import Settings
from financial_pipeline.repository import FinancialDataRepository

CSV_CONTENT = """symbol,date,open,high,low,close,volume
AAPL,2024-01-02,187.15,188.44,183.89,185.64,82488700
MSFT,2024-01-02,373.86,375.90,366.77,370.87,25258600
"""


def _client(tmp_path, engine: Engine) -> TestClient:
    csv_path = tmp_path / "market_data.csv"
    csv_path.write_text(CSV_CONTENT, encoding="utf-8")
    app = create_app(
        settings=Settings(csv_source_path=csv_path),
        engine=engine,
    )
    return TestClient(app)


def test_health_and_openapi_docs_are_available(
    tmp_path,
    database_engine: Engine,
) -> None:
    with _client(tmp_path, database_engine) as client:
        response = client.get("/health")
        docs = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}
    assert docs.status_code == 200
    assert "/pipeline/run" in docs.json()["paths"]


def test_pipeline_status_and_quality_endpoints_return_saved_results(
    tmp_path,
    database_engine: Engine,
) -> None:
    with _client(tmp_path, database_engine) as client:
        run_response = client.post("/pipeline/run")
        run_id = run_response.json()["run_id"]
        status_response = client.get("/pipeline/status", params={"run_id": run_id})
        report_response = client.get("/quality/report", params={"run_id": run_id})

    assert run_response.status_code == 201
    assert run_response.json()["status"] == "completed"
    assert run_response.json()["total_records"] == 2
    assert status_response.status_code == 200
    assert status_response.json()["run_id"] == run_id
    assert status_response.json()["status"] == "completed"
    assert report_response.status_code == 200
    assert report_response.json()["valid_records"] == 2
    assert report_response.json()["rejected_details"] == []


def test_market_data_endpoint_filters_and_paginates(
    tmp_path,
    database_engine: Engine,
) -> None:
    with _client(tmp_path, database_engine) as client:
        client.post("/pipeline/run")
        all_records = client.get("/market-data", params={"limit": 1})
        symbol_records = client.get("/market-data", params={"symbol": "aapl"})
        invalid_limit = client.get("/market-data", params={"limit": 0})

    assert all_records.status_code == 200
    assert len(all_records.json()["records"]) == 1
    assert symbol_records.status_code == 200
    assert len(symbol_records.json()["records"]) == 1
    assert symbol_records.json()["records"][0]["symbol"] == "AAPL"
    assert invalid_limit.status_code == 422


def test_missing_source_returns_client_error_and_persists_failed_status(
    tmp_path,
    database_engine: Engine,
) -> None:
    app = create_app(
        settings=Settings(csv_source_path=tmp_path / "missing.csv"),
        engine=database_engine,
    )
    with TestClient(app) as client:
        response = client.post("/pipeline/run")
        run_id = response.json()["detail"]["run_id"]
        status_response = client.get("/pipeline/status", params={"run_id": run_id})

    assert response.status_code == 422
    assert response.json()["detail"]["stage"] == "ingestion"
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "failed"


def test_database_dependent_routes_report_unconfigured_database(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app(settings=Settings(_env_file=None))

    with TestClient(app) as client:
        health = client.get("/health")
        status_response = client.get("/pipeline/status")
        run_response = client.post("/pipeline/run")

    assert health.status_code == 503
    assert status_response.status_code == 503
    assert run_response.status_code == 503


def test_status_and_quality_routes_return_not_found_before_first_run(
    tmp_path,
    database_engine: Engine,
) -> None:
    with _client(tmp_path, database_engine) as client:
        status_response = client.get("/pipeline/status")
        report_response = client.get("/quality/report")

    assert status_response.status_code == 404
    assert report_response.status_code == 404


def test_pipeline_persistence_failure_returns_500_and_failed_run(
    tmp_path,
    database_engine: Engine,
    monkeypatch,
) -> None:
    def fail_upsert(self, records):
        raise RuntimeError("forced database failure")

    monkeypatch.setattr(FinancialDataRepository, "upsert_market_data", fail_upsert)
    with _client(tmp_path, database_engine) as client:
        response = client.post("/pipeline/run")
        run_id = response.json()["detail"]["run_id"]
        status_response = client.get("/pipeline/status", params={"run_id": run_id})

    assert response.status_code == 500
    assert response.json()["detail"]["stage"] == "persistence"
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "failed"


def test_database_read_errors_return_safe_service_unavailable_response(
    tmp_path,
    database_engine: Engine,
    monkeypatch,
) -> None:
    def fail_latest_run(self):
        raise SQLAlchemyError("database driver failure")

    monkeypatch.setattr(FinancialDataRepository, "get_latest_run", fail_latest_run)
    with _client(tmp_path, database_engine) as client:
        response = client.get("/pipeline/status")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database operation failed."}
