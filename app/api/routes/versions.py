from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.core.security import get_current_tenant
from app.db.database import get_db
from app.repositories import version_repository
from app.schemas import VersionDetail, VersionList, VersionSummary

router = APIRouter()


@router.get(
    "/v1/tenants/{tenant}/datasets/{dataset}/versions",
    response_model=VersionList,
    dependencies=[Depends(get_current_tenant)],
)
def list_dataset_versions(tenant: str, dataset: str, session: Session = Depends(get_db)) -> VersionList:
    versions = version_repository.list_versions(session, tenant, dataset)
    if not versions:
        raise ApplicationError(
            status_code=404,
            type_uri="urn:schoolsync:problem:dataset_not_found",
            title="Dataset not found",
            detail="No schema versions were found for this dataset.",
        )
    return VersionList(
        dataset=dataset,
        versions=[
            VersionSummary(
                version=version.version_number,
                change_type=version.change_type,
                created_at=version.created_at,
            )
            for version in versions
        ],
    )


@router.get(
    "/v1/tenants/{tenant}/datasets/{dataset}/versions/{version}",
    response_model=VersionDetail,
    dependencies=[Depends(get_current_tenant)],
)
def get_dataset_version(
    tenant: str,
    dataset: str,
    version: int,
    session: Session = Depends(get_db),
) -> VersionDetail:
    record = version_repository.get_version(session, tenant, dataset, version)
    if record is None:
        raise ApplicationError(
            status_code=404,
            type_uri="urn:schoolsync:problem:version_not_found",
            title="Version not found",
            detail="The requested schema version was not found.",
        )
    return VersionDetail(
        dataset=record.dataset,
        version=record.version_number,
        change_type=record.change_type,
        columns=record.schema_definition.get("columns", []),
        created_at=record.created_at,
    )
