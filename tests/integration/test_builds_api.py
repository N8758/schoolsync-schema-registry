from __future__ import annotations

import uuid

from sqlalchemy import delete, select, text

from app.db.models import BuildJob, CleanTableRegistry, RejectedValue, SchemaVersion, Suggestion
from app.workers.build_worker import _insert_rejections
from app.workers import build_worker


def test_build_api_runs_worker_and_records_rejected_values(
    api, add_rows, dataset_name, test_database, monkeypatch
) -> None:
    client, keys = api
    tenant = "green_valley"
    api_key = next(key for key, value in keys.items() if value == tenant)
    engine, factory = test_database
    monkeypatch.setattr(build_worker, "SessionLocal", factory)
    add_rows(
        tenant,
        [
            {"Code": f"S{index}", "Marks": "invalid" if index == 3 else str(index)}
            for index in range(1, 1001)
        ],
    )
    headers = {"X-Api-Key": api_key}
    suggestion = client.post(
        f"/v1/tenants/{tenant}/suggestions",
        headers=headers,
        json={
            "dataset": dataset_name,
            "columns": [
                {
                    "source_name": "Code",
                    "meaning": "student_id",
                    "type": "text",
                    "can_be_empty": False,
                    "part_of_id": True,
                },
                {
                    "source_name": "Marks",
                    "meaning": "marks",
                    "type": "integer",
                    "can_be_empty": True,
                    "part_of_id": False,
                },
            ],
        },
    )
    assert suggestion.status_code == 201, suggestion.text
    version = suggestion.json()["version"]

    response = client.post(
        f"/v1/tenants/{tenant}/datasets/{dataset_name}/builds",
        headers=headers,
        json={"version": version},
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    result = client.get(f"/v1/tenants/{tenant}/jobs/{job_id}", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "succeeded"
    assert (
        result.json()["rows_received"],
        result.json()["rows_loaded"],
        result.json()["rows_rejected"],
    ) == (1000, 999, 1)

    with factory() as session:
        rejection = session.scalar(
            select(RejectedValue).where(
                RejectedValue.tenant_id == tenant,
                RejectedValue.dataset == dataset_name,
                RejectedValue.column_name == "Marks",
            )
        )
        assert rejection is not None
        assert rejection.original_value == "invalid"
        assert rejection.rejection_reason == "cannot_convert"

    with engine.begin() as connection:
        physical_name = connection.execute(
            select(CleanTableRegistry.physical_table_name).where(
                CleanTableRegistry.tenant_id == tenant,
                CleanTableRegistry.dataset == dataset_name,
            )
        ).scalar_one_or_none()
        if physical_name is not None:
            quote = connection.dialect.identifier_preparer.quote_identifier
            connection.execute(text(f"DROP TABLE IF EXISTS {quote(physical_name)}"))
        connection.execute(delete(CleanTableRegistry).where(CleanTableRegistry.dataset == dataset_name))
        connection.execute(delete(RejectedValue).where(RejectedValue.dataset == dataset_name))
        connection.execute(delete(BuildJob).where(BuildJob.dataset == dataset_name))
        connection.execute(delete(Suggestion).where(Suggestion.dataset == dataset_name))
        connection.execute(delete(SchemaVersion).where(SchemaVersion.dataset == dataset_name))


def test_rejection_insert_includes_tenant_dataset_and_version(test_database) -> None:
    engine, factory = test_database
    connection = engine.connect()
    transaction = connection.begin()
    session = factory(bind=connection)
    version_id = uuid.uuid4()
    try:
        session.add(
            SchemaVersion(
                id=version_id,
                tenant_id="build-regression-tenant",
                dataset="build-regression-dataset",
                version_number=1,
                schema_definition={"columns": []},
                change_type="first_version",
            )
        )
        session.flush()
        session.execute(
            text(
                "CREATE TEMP TABLE build_regression_stage ("
                "source_file text, source_row integer, raw_0 text, empty_0 boolean, "
                "cast_0 bigint, duplicate_rank bigint)"
            )
        )
        session.execute(
            text(
                "INSERT INTO build_regression_stage "
                "(source_file, source_row, raw_0, empty_0, cast_0, duplicate_rank) "
                "VALUES ('source.csv', 1, 'invalid', false, NULL, 1)"
            )
        )
        _insert_rejections(
            session,
            "build-regression-tenant",
            "build-regression-dataset",
            version_id,
            "build_regression_stage",
            [
                {
                    "source_name": "Record ID",
                    "type": "integer",
                    "can_be_empty": False,
                    "part_of_id": True,
                }
            ],
        )
        rejection = session.scalar(
            select(RejectedValue).where(
                RejectedValue.tenant_id == "build-regression-tenant",
                RejectedValue.dataset == "build-regression-dataset",
                RejectedValue.version_id == version_id,
            )
        )
        assert rejection is not None
        assert rejection.column_name == "Record ID"
        assert rejection.original_value == "invalid"
        assert rejection.rejection_reason == "cannot_convert"
    finally:
        session.close()
        transaction.rollback()
        connection.close()
