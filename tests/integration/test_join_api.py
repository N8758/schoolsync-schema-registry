from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, text

from app.core.security import load_tenants
from app.db.models import BuildJob, CleanTableRegistry, SchemaVersion


@pytest.fixture
def join_datasets(test_database):
    _, factory = test_database
    tenant = "sunrise"
    suffix = uuid.uuid4().hex[:12]
    names = [f"join_left_{suffix}", f"join_right_{suffix}"]
    table_names = [f"clean_join_{suffix}_left", f"clean_join_{suffix}_right"]
    version_ids = [uuid.uuid4(), uuid.uuid4()]
    job_ids = [uuid.uuid4(), uuid.uuid4()]

    def create_rows(left_values: list[str], right_values: list[str]) -> None:
        for dataset, table_name, version_id, job_id, values in zip(
            names,
            table_names,
            version_ids,
            job_ids,
            (left_values, right_values),
            strict=True,
        ):
            schema = {
                "columns": [
                    {
                        "source_name": "Student ID",
                        "meaning": "student_id",
                        "type": "text",
                    }
                ]
            }
            with factory.begin() as session:
                quote = session.get_bind().dialect.identifier_preparer.quote_identifier
                session.execute(
                    text(f"CREATE TABLE {quote(table_name)} (student_id TEXT)")
                )
                session.execute(
                    text(f"INSERT INTO {quote(table_name)} (student_id) VALUES (:value)"),
                    [{"value": value} for value in values],
                )
                version = SchemaVersion(
                    id=version_id,
                    tenant_id=tenant,
                    dataset=dataset,
                    version_number=1,
                    schema_definition=schema,
                    change_type="first_version",
                )
                session.add(version)
                session.flush()
                session.add(
                    BuildJob(
                        id=job_id,
                        tenant_id=tenant,
                        dataset=dataset,
                        version_id=version_id,
                        version_number=1,
                        status="succeeded",
                        rows_received=len(values),
                        rows_loaded=len(values),
                        rows_rejected=0,
                    )
                )
                session.flush()
                session.add(
                    CleanTableRegistry(
                        tenant_id=tenant,
                        dataset=dataset,
                        version_id=version_id,
                        physical_table_name=table_name,
                        build_job_id=job_id,
                        loaded_row_count=len(values),
                    )
                )

    yield tenant, names, create_rows

    with factory.begin() as session:
        quote = session.get_bind().dialect.identifier_preparer.quote_identifier
        for table_name in table_names:
            session.execute(text(f"DROP TABLE IF EXISTS {quote(table_name)}"))
        session.execute(delete(CleanTableRegistry).where(CleanTableRegistry.dataset.in_(names)))
        session.execute(delete(BuildJob).where(BuildJob.dataset.in_(names)))
        session.execute(delete(SchemaVersion).where(SchemaVersion.dataset.in_(names)))


def _headers(tenant: str) -> dict[str, str]:
    key = next(key for key, value in load_tenants().items() if value == tenant)
    return {"X-Api-Key": key}


def _check(client, tenant: str, datasets: list[str]):
    return client.post(
        f"/v1/tenants/{tenant}/joins/check",
        headers=_headers(tenant),
        json={
            "left": {"dataset": datasets[0], "column": "student_id"},
            "right": {"dataset": datasets[1], "column": "student_id"},
        },
    )


def test_sunrise_join_is_many_to_one_and_safe(api, join_datasets) -> None:
    client, _ = api
    tenant, datasets, create_rows = join_datasets
    create_rows(["S1", "S1", "S2"], ["S1", "S2"])

    response = _check(client, tenant, datasets)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "many_to_one"
    assert body["left_unique"] is False
    assert body["right_unique"] is True
    assert body["double_counts"] is False
    assert body["match_rate"] == 1.0
    assert body["decision"] == "safe"


def test_green_valley_join_detects_duplicate_right_matches(api, join_datasets) -> None:
    client, _ = api
    tenant, datasets, create_rows = join_datasets
    create_rows(["S1", "S1", "S2"], ["S1", "S1", "S2"])

    response = _check(client, tenant, datasets)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["left_unique"] is False
    assert body["right_unique"] is False
    assert body["double_counts"] is True
    assert body["kind"] == "many_to_many"
    assert body["decision"] == "unsafe"
