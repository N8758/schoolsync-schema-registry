from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy import func, select

from app.db.models import SchemaVersion, Suggestion as SuggestionRecord


def _headers(keys, tenant="green_valley"):
    return {"X-Api-Key": next(key for key, value in keys.items() if value == tenant)}


def _column(source_name, meaning, kind="text", *, required=False, is_id=False):
    return {
        "source_name": source_name,
        "meaning": meaning,
        "type": kind,
        "can_be_empty": not required,
        "part_of_id": is_id,
    }


def _suggest(client, keys, dataset, columns, tenant="green_valley"):
    return client.post(
        f"/v1/tenants/{tenant}/suggestions",
        headers=_headers(keys, tenant),
        json={"dataset": dataset, "columns": columns},
    )


def test_get_suggestion_returns_saved_result_with_tenant_isolation(api, add_rows, dataset_name):
    client, keys = api
    add_rows("green_valley", [{"ID": "a", "Name": "Ada"}, {"ID": "b", "Name": "Bo"}])
    columns = [_column("ID", "student_id", is_id=True), _column("Name", "student_name")]
    submitted = _suggest(client, keys, dataset_name, columns)
    assert submitted.status_code == 201
    suggestion_id = submitted.json()["suggestion_id"]

    detail = client.get(
        f"/v1/tenants/green_valley/suggestions/{suggestion_id}",
        headers=_headers(keys),
    )
    assert detail.status_code == 200
    assert detail.json() == submitted.json()

    cross_tenant = client.get(
        f"/v1/tenants/sunrise/suggestions/{suggestion_id}",
        headers=_headers(keys, "sunrise"),
    )
    assert cross_tenant.status_code == 404
    assert cross_tenant.headers["content-type"].startswith("application/problem+json")


def test_approved_suggestion_creates_and_reuses_initial_version(api, add_rows, dataset_name, test_database):
    client, keys = api
    add_rows("green_valley", [{"ID": "a", "Name": "Ada"}, {"ID": "b", "Name": "Bo"}])
    columns = [_column("ID", "student_id", is_id=True), _column("Name", "student_name")]
    first = _suggest(client, keys, dataset_name, columns)
    assert first.status_code == 201
    result = first.json()
    assert result["decision"] == "approved"
    assert result["version"] == 1
    assert result["change_type"] == "first_version"

    history = client.get(
        f"/v1/tenants/green_valley/datasets/{dataset_name}/versions",
        headers=_headers(keys),
    )
    assert history.status_code == 200
    assert history.json()["versions"][0]["version"] == 1
    detail = client.get(
        f"/v1/tenants/green_valley/datasets/{dataset_name}/versions/1",
        headers=_headers(keys),
    )
    assert detail.status_code == 200
    assert [column["source_name"] for column in detail.json()["columns"]] == ["ID", "Name"]

    repeated = _suggest(client, keys, dataset_name, list(reversed(columns)))
    assert repeated.status_code == 201
    assert repeated.json()["decision"] == "approved"
    assert repeated.json()["version"] == 1
    assert repeated.json()["change_type"] is None
    _, factory = test_database
    with factory() as session:
        count = session.scalar(
            select(func.count()).select_from(SchemaVersion).where(
                SchemaVersion.tenant_id == "green_valley",
                SchemaVersion.dataset == dataset_name,
            )
        )
    assert count == 1


def test_needs_review_can_be_corrected_and_original_is_preserved(api, add_rows, dataset_name, test_database):
    client, keys = api
    add_rows("green_valley", [{"Student Code": "001"}, {"Student Code": "002"}])
    columns = [_column("Student Code", "student_id", "integer", is_id=True)]
    submitted = _suggest(client, keys, dataset_name, columns)
    assert submitted.status_code == 201
    initial = submitted.json()
    assert initial["decision"] == "needs_review"

    approved = client.post(
        f"/v1/tenants/green_valley/suggestions/{initial['suggestion_id']}/approve",
        headers=_headers(keys),
        json={
            "approved_by": "reviewer-1",
            "columns": [{"source_name": "Student Code", "type": "text"}],
        },
    )
    assert approved.status_code == 200
    assert approved.json()["decision"] == "approved"
    assert approved.json()["version"] == 1

    _, factory = test_database
    with factory() as session:
        record = session.scalar(
            select(SuggestionRecord).where(SuggestionRecord.id == UUID(initial["suggestion_id"]))
        )
        assert record.original_columns[0]["type"] == "integer"
        assert record.validation_decision == "approved"
        assert record.validation_results["initial_validation"]["decision"] == "needs_review"
        assert record.validation_results["approval_history"][0]["approved_by"] == "reviewer-1"
        assert record.validation_results["approval_history"][0]["columns"][0]["type"] == "text"

    repeated = client.post(
        f"/v1/tenants/green_valley/suggestions/{initial['suggestion_id']}/approve",
        headers=_headers(keys),
        json={},
    )
    assert repeated.status_code == 409
    assert repeated.headers["content-type"].startswith("application/problem+json")


def test_rejected_suggestion_is_saved_without_version(api, add_rows, dataset_name, test_database):
    client, keys = api
    add_rows("green_valley", [{"Actual": "present"}])
    submitted = _suggest(
        client,
        keys,
        dataset_name,
        [_column("Actual", "student_id", is_id=True), _column("Missing", "student_name")],
    )
    assert submitted.status_code == 201
    assert submitted.json()["decision"] == "rejected"
    assert submitted.json()["version"] is None
    _, factory = test_database
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(SchemaVersion).where(SchemaVersion.dataset == dataset_name)
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(SuggestionRecord).where(SuggestionRecord.dataset == dataset_name)
        ) == 1


def test_required_removal_and_id_change_wait_for_human_approval(api, add_rows, dataset_name):
    client, keys = api
    add_rows(
        "green_valley",
        [{"ID": "a", "Name": "Ada", "Alt": "x"}, {"ID": "b", "Name": "Bo", "Alt": "y"}],
    )
    initial_columns = [
        _column("ID", "student_id", is_id=True),
        _column("Name", "student_name", required=True),
        _column("Alt", "other"),
    ]
    initial = _suggest(client, keys, dataset_name, initial_columns).json()
    assert initial["decision"] == "approved"

    removed = _suggest(
        client,
        keys,
        dataset_name,
        [initial_columns[0], initial_columns[2]],
    ).json()
    assert removed["decision"] == "needs_review"
    assert removed["change_type"] == "column_removed"
    assert any("required column" in reason for reason in removed["reasons"])
    approval = client.post(
        f"/v1/tenants/green_valley/suggestions/{removed['suggestion_id']}/approve",
        headers=_headers(keys),
        json={},
    )
    assert approval.status_code == 200
    assert approval.json()["version"] == 2

    changed_id = _suggest(
        client,
        keys,
        dataset_name,
        [
            _column("ID", "student_id"),
            _column("Name", "student_name", required=True),
            _column("Alt", "other", is_id=True),
        ],
    ).json()
    assert changed_id["decision"] == "needs_review"
    assert any("ID columns" in reason for reason in changed_id["reasons"])
    id_approval = client.post(
        f"/v1/tenants/green_valley/suggestions/{changed_id['suggestion_id']}/approve",
        headers=_headers(keys),
        json={},
    )
    assert id_approval.status_code == 200
    assert id_approval.json()["version"] == 3


def test_missing_key_is_401_and_cross_tenant_version_is_404(api, add_rows, dataset_name):
    client, keys = api
    add_rows("green_valley", [{"ID": "a"}])
    created = _suggest(
        client,
        keys,
        dataset_name,
        [_column("ID", "student_id", is_id=True)],
    )
    assert created.status_code == 201

    missing_key = client.get(f"/v1/tenants/green_valley/datasets/{dataset_name}/versions")
    assert missing_key.status_code == 401
    assert missing_key.headers["content-type"].startswith("application/problem+json")
    unknown_key = client.get(
        f"/v1/tenants/green_valley/datasets/{dataset_name}/versions",
        headers={"X-Api-Key": "unknown-key"},
    )
    assert unknown_key.status_code == 401

    wrong_path_tenant = client.get(
        f"/v1/tenants/sunrise/datasets/{dataset_name}/versions",
        headers=_headers(keys, "green_valley"),
    )
    assert wrong_path_tenant.status_code == 404
    assert wrong_path_tenant.headers["content-type"].startswith("application/problem+json")

    key = next(key for key, tenant in keys.items() if tenant == "sunrise")
    isolated = client.get(
        f"/v1/tenants/sunrise/datasets/{dataset_name}/versions/1",
        headers={"X-Api-Key": key},
    )
    assert isolated.status_code == 404


def test_transaction_rolls_back_version_when_suggestion_persistence_fails(
    api, add_rows, dataset_name, test_database, monkeypatch
):
    client, keys = api
    add_rows("green_valley", [{"ID": "a"}])

    def fail_add(session, record):
        raise RuntimeError("forced persistence failure")

    from app.services import tenant_service

    monkeypatch.setattr(tenant_service.suggestion_repository, "add_suggestion", fail_add)
    response = _suggest(client, keys, dataset_name, [_column("ID", "student_id", is_id=True)])
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "traceback" not in response.text.lower()
    _, factory = test_database
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(SchemaVersion).where(SchemaVersion.dataset == dataset_name)
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(SuggestionRecord).where(SuggestionRecord.dataset == dataset_name)
        ) == 0
