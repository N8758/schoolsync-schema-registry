from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.db.models import SchemaVersion
from app.repositories.version_repository import create_or_get_version


def test_concurrent_creation_of_same_schema_is_serialized(test_database, dataset_name):
    _, factory = test_database
    schema = {
        "columns": [
            {
                "source_name": "ID",
                "meaning": "student_id",
                "type": "text",
                "can_be_empty": False,
                "part_of_id": True,
                "empty_values": [],
            }
        ]
    }

    def create_version():
        with factory() as session:
            with session.begin():
                version, created = create_or_get_version(
                    session,
                    "green_valley",
                    dataset_name,
                    schema,
                    "first_version",
                )
                return version.id, version.version_number, created

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: create_version(), range(5)))
    assert {version_id for version_id, _, _ in results}.__len__() == 1
    assert {version_number for _, version_number, _ in results} == {1}
    assert sum(created for _, _, created in results) == 1
    with factory() as session:
        count = session.scalar(
            select(func.count()).select_from(SchemaVersion).where(
                SchemaVersion.tenant_id == "green_valley",
                SchemaVersion.dataset == dataset_name,
            )
        )
    assert count == 1
