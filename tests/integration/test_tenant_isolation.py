from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from sqlalchemy import delete, text

from app.db.models import BuildJob, CleanTableRegistry, RejectedValue, SchemaVersion, Suggestion


@pytest.fixture
def tenant_b_resources(test_database) -> Generator[tuple[str, uuid.UUID, str], None, None]:
    engine, factory = test_database
    tenant = "sunrise"
    dataset = "isolation_" + uuid.uuid4().hex[:12]
    version_id = uuid.uuid4()
    suggestion_id = uuid.uuid4()
    job_id = uuid.uuid4()
    table_name = "clean_isolation_" + uuid.uuid4().hex[:12]

    with factory.begin() as session:
        quote = session.get_bind().dialect.identifier_preparer.quote_identifier
        session.execute(text(f"CREATE TABLE {quote(table_name)} (student_id TEXT)"))
        session.execute(
            text(f"INSERT INTO {quote(table_name)} (student_id) VALUES ('S1'), ('S2')")
        )
        version = SchemaVersion(
            id=version_id,
            tenant_id=tenant,
            dataset=dataset,
            version_number=1,
            schema_definition={
                "columns": [
                    {
                        "source_name": "Code",
                        "meaning": "student_id",
                        "type": "text",
                        "can_be_empty": False,
                        "part_of_id": True,
                    }
                ]
            },
            change_type="first_version",
        )
        session.add(version)
        session.flush()
        session.add(
            Suggestion(
                id=suggestion_id,
                tenant_id=tenant,
                dataset=dataset,
                original_columns=[],
                validation_decision="approved",
                validation_results={
                    "suggestion_id": str(suggestion_id),
                    "dataset": dataset,
                    "decision": "approved",
                    "version": 1,
                    "change_type": "first_version",
                    "checks": [],
                },
                approved_version_id=version_id,
            )
        )
        session.add(
            BuildJob(
                id=job_id,
                tenant_id=tenant,
                dataset=dataset,
                version_id=version_id,
                version_number=1,
                status="succeeded",
                rows_received=2,
                rows_loaded=2,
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
                loaded_row_count=2,
            )
        )

    try:
        yield dataset, suggestion_id, str(job_id)
    finally:
        with engine.begin() as connection:
            quote = connection.dialect.identifier_preparer.quote_identifier
            connection.execute(text(f"DROP TABLE IF EXISTS {quote(table_name)}"))
            connection.execute(
                delete(CleanTableRegistry).where(
                    CleanTableRegistry.tenant_id == tenant,
                    CleanTableRegistry.dataset == dataset,
                )
            )
            connection.execute(
                delete(RejectedValue).where(
                    RejectedValue.tenant_id == tenant,
                    RejectedValue.dataset == dataset,
                )
            )
            connection.execute(
                delete(BuildJob).where(
                    BuildJob.tenant_id == tenant,
                    BuildJob.dataset == dataset,
                )
            )
            connection.execute(
                delete(Suggestion).where(
                    Suggestion.tenant_id == tenant,
                    Suggestion.dataset == dataset,
                )
            )
            connection.execute(
                text(
                    "UPDATE schema_versions SET previous_version_id = NULL "
                    "WHERE tenant_id = :tenant AND dataset = :dataset"
                ),
                {"tenant": tenant, "dataset": dataset},
            )
            connection.execute(
                delete(SchemaVersion).where(
                    SchemaVersion.tenant_id == tenant,
                    SchemaVersion.dataset == dataset,
                )
            )


def test_cross_tenant_resources_return_not_found(api, tenant_b_resources) -> None:
    client, keys = api
    tenant_a = "green_valley"
    key_a = next(key for key, tenant in keys.items() if tenant == tenant_a)
    dataset, suggestion_id, job_id = tenant_b_resources
    headers = {"X-Api-Key": key_a}
    responses = [
        client.get(
            f"/v1/tenants/{tenant_a}/suggestions/{suggestion_id}",
            headers=headers,
        ),
        client.get(
            f"/v1/tenants/{tenant_a}/datasets/{dataset}/versions",
            headers=headers,
        ),
        client.get(
            f"/v1/tenants/{tenant_a}/datasets/{dataset}/versions/1",
            headers=headers,
        ),
        client.get(f"/v1/tenants/{tenant_a}/jobs/{job_id}", headers=headers),
        client.get(
            f"/v1/tenants/{tenant_a}/datasets/{dataset}/rows?version=1",
            headers=headers,
        ),
        client.get(
            f"/v1/tenants/{tenant_a}/datasets/{dataset}/rejected?version=1",
            headers=headers,
        ),
        client.post(
            f"/v1/tenants/{tenant_a}/joins/check",
            headers=headers,
            json={
                "left": {"dataset": dataset, "column": "student_id"},
                "right": {"dataset": dataset, "column": "student_id"},
            },
        ),
    ]
    for response in responses:
        assert response.status_code == 404, response.text
        assert response.headers["content-type"].startswith("application/problem+json")
