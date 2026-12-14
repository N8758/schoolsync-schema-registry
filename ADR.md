# Architecture Decision Record

## Status

Accepted for the current SchoolSync assignment implementation.

## Application and database access

The API uses synchronous FastAPI handlers and synchronous SQLAlchemy sessions with PostgreSQL. The assignment's ingestion, validation, and bulk SQL needs are database-oriented; async database access would add complexity without a required concurrent I/O benefit. SQLAlchemy sessions are request-scoped, and the build worker opens and closes its own session.

PostgreSQL is the source of truth. `raw_records` remains owned by the supplied seed loader and is excluded from application migrations. Application persistence uses PostgreSQL JSONB for raw suggestions, validation results, and immutable schema definitions.

## Tenant authentication and isolation

The `X-Api-Key` maps centrally to one tenant using the supplied tenant configuration. A key/path tenant mismatch returns 404 to avoid disclosing tenant membership. Queries for versions, suggestions, jobs, clean-table registrations, and join inputs are constrained by the authenticated tenant. API keys are compared in constant time and are redacted from logs.

This simple file-backed mapping matches the assignment's two-tenant environment and avoids an external identity service. A larger deployment would need managed key rotation and storage.

## Suggestions and schema versions

Suggestion validation remains separate from persistence. A version is written only when approval rules permit it. Versions are immutable records; a PostgreSQL advisory transaction lock serializes per-tenant, per-dataset version creation and prevents duplicate sequence numbers under concurrent requests. An identical latest definition reuses the existing version.

Human corrections are merged into a separate approved result so the submitted AI proposal and approval history remain available. Required-column removal and ID changes require human review.

## Builds and clean data

Build conversion and classification happen in PostgreSQL set-based operations rather than per-row Python inserts. Generated table names and schema meanings are quoted as identifiers; data values are bound parameters. A transaction creates staging data, replaces the version's clean rows, records rejected values, updates the registry, and marks the job successful. A rollback preserves the last completed build. Repeating a version build replaces its rows, making the operation idempotent.

Jobs run through FastAPI's in-process background task support. This avoids Redis and additional infrastructure for the assignment. The trade-off is that an application process restart can interrupt work; durable retries and distributed worker coordination are outside this deployment design.

## Pagination, errors, and join checks

Rows and rejection pages use encoded cursors based on stable source-file and source-row positions. Application errors follow `application/problem+json`; stack traces remain server-side.

Join safety is calculated from the selected built tables, not inferred from column names. The service excludes empty keys, measures uniqueness on both sides, computes the share of non-empty left keys with a match, and detects whether any left row would match multiple right rows. A join is safe only when it causes no double counting and the match rate is at least 95 percent.

## Migrations and tests

Alembic reads the application URL from settings and imports application metadata. Its object filter prevents migration autogeneration from claiming the loader-owned `raw_records` table. Unit tests cover isolated logic; integration tests target `schoolsync_test`; public tests exercise the running service against the seeded assignment database.

## Deferred options

The contract's `/activate` and `/rollback` operations are marked bonus and are not implemented. There is no external queue, cache, or service dependency.
