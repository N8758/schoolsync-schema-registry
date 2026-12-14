from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import load_tenants
from app.db.database import Base, get_db
from app.db.models import BuildJob, CleanTableRegistry, RejectedValue, SchemaVersion, Suggestion
from app.main import app


@pytest.fixture(scope="session")
def test_database() -> Generator[tuple[object, sessionmaker], None, None]:
    database_url = make_url(settings.TEST_DATABASE_URL)
    if database_url.database != "schoolsync_test":
        raise RuntimeError("TEST_DATABASE_URL must target schoolsync_test")
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+psycopg")
    engine = create_engine(database_url, pool_pre_ping=True)
    with engine.connect() as connection:
        actual_database = connection.execute(text("SELECT current_database()")).scalar_one()
        if actual_database != "schoolsync_test":
            raise RuntimeError("Connected test database is not schoolsync_test")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS raw_records ("
                "id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, dataset TEXT NOT NULL, "
                "source_file TEXT NOT NULL, source_row INTEGER NOT NULL, row_data JSONB NOT NULL, "
                "received_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS raw_records_tenant_dataset_idx "
                "ON raw_records (tenant_id, dataset, source_file, source_row)"
            )
        )
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield engine, factory
    engine.dispose()


@pytest.fixture
def dataset_name(test_database) -> Generator[str, None, None]:
    engine, _ = test_database
    dataset = "stage5_" + uuid.uuid4().hex[:16]
    yield dataset
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM suggestions WHERE dataset = :dataset"), {"dataset": dataset})
        connection.execute(
            text("UPDATE schema_versions SET previous_version_id = NULL WHERE dataset = :dataset"),
            {"dataset": dataset},
        )
        connection.execute(text("DELETE FROM schema_versions WHERE dataset = :dataset"), {"dataset": dataset})
        connection.execute(text("DELETE FROM raw_records WHERE dataset = :dataset"), {"dataset": dataset})


@pytest.fixture
def add_rows(test_database, dataset_name) -> Generator[Callable, None, None]:
    engine, _ = test_database

    def insert(tenant: str, rows: list[dict], source_file: str = "stage5.csv") -> None:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO raw_records (tenant_id, dataset, source_file, source_row, row_data) "
                    "VALUES (:tenant_id, :dataset, :source_file, :source_row, CAST(:row_data AS jsonb))"
                ),
                [
                    {
                        "tenant_id": tenant,
                        "dataset": dataset_name,
                        "source_file": source_file,
                        "source_row": index,
                        "row_data": json.dumps(row),
                    }
                    for index, row in enumerate(rows, start=1)
                ],
            )

    yield insert


@pytest.fixture
def api(test_database) -> Generator[tuple[TestClient, dict[str, str]], None, None]:
    _, factory = test_database

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, load_tenants()
    finally:
        app.dependency_overrides.pop(get_db, None)
