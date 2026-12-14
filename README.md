# SchoolSync — Schema Registry & Clean-Table Service

A backend service built with **Python, FastAPI and PostgreSQL** for validating AI-generated schema suggestions, managing immutable schema versions, building typed clean tables, and checking whether datasets can be joined safely.

## 1. Overview

SchoolSync receives raw school data in different formats. The service validates proposed schemas against the actual data before allowing them to be approved and used to build clean tables.

The service supports two school groups:

- **Green Valley Schools**
- **Sunrise Academy**

It protects important data characteristics such as leading zeros in student IDs, invalid date formats, missing required values, duplicate identifiers and unsafe joins.

## 2. Technology Stack

- Python 3.11+
- FastAPI
- PostgreSQL 16
- SQLAlchemy
- Alembic
- Pydantic
- Pytest
- HTTPX

## 3. Core Features

### Schema validation
- Validates suggested column types against actual raw data.
- Applies the 0.1% conversion-failure threshold.
- Detects leading-zero identifiers.
- Detects ambiguous date formats.
- Checks required columns and composite identifiers.
- Reports validation results and failed values.

### Schema versioning
- Saves approved schemas as immutable versions.
- Avoids creating duplicate versions for identical designs.
- Records changes between versions.
- Supports human approval of suggestions requiring review.

### Clean-table building
- Converts raw records into typed clean tables.
- Tracks loaded and rejected rows.
- Preserves rejection details and reasons.
- Supports rebuilding without duplicate rows.
- Keeps different schema versions available independently.

### Join validation
- Checks joins using actual dataset values.
- Evaluates uniqueness and matching records.
- Identifies joins that could cause duplicate counting.

### Tenant isolation
- Uses API-key authentication through the `X-Api-Key` header.
- Enforces tenant-level data isolation.
- Returns 404 for cross-tenant resource access.

## 4. Prerequisites

Install the following:

- Python 3.11 or newer
- PostgreSQL 16
- GNU Make

Docker is not required.

## 5. Project Setup

### Step 1: Clone the repository

```bash
git clone https://github.com/N8758/schoolsync-schema-registry.git
cd schoolsync-schema-registry
```

### Step 2: Create a virtual environment and install dependencies

```bash
make setup
```

On Windows without GNU Make:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r tests/public/requirements.txt
```

### Step 3: Configure environment variables

Copy `.env.example` to `.env` and configure the database connection values.

Create a PostgreSQL role and the two databases if they do not already exist:

```bash
psql -U postgres -d postgres -c "CREATE ROLE schoolsync LOGIN PASSWORD 'replace-with-a-strong-password';"
psql -U postgres -d postgres -c "CREATE DATABASE schoolsync OWNER schoolsync;"
psql -U postgres -d postgres -c "CREATE DATABASE schoolsync_test OWNER schoolsync;"
```

Example:

```env
DATABASE_URL=postgresql://schoolsync:replace-with-a-strong-password@localhost:5432/schoolsync
TEST_DATABASE_URL=postgresql://schoolsync:replace-with-a-strong-password@localhost:5432/schoolsync_test
```

The `postgresql://` URL format works with both SQLAlchemy and the seed loader. Settings load `.env`; the seed loader and public test client read `DATABASE_URL` from the process environment. In Bash, export the values before running those commands:

```bash
set -a
. ./.env
set +a
```

In PowerShell, set them from `.env` without printing the values:

```powershell
$env:DATABASE_URL = ((Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1) -split '=', 2)[1]
$env:TEST_DATABASE_URL = ((Get-Content .env | Where-Object { $_ -match '^TEST_DATABASE_URL=' } | Select-Object -First 1) -split '=', 2)[1]
$env:BASE_URL = 'http://127.0.0.1:8000'
```

Use your own PostgreSQL credentials, URL-encoding reserved characters in passwords. Never commit `.env` or actual credentials. The application and test URLs must target separate databases; integration tests require the latter database to be named `schoolsync_test`.

### Step 4: Apply database migrations

```bash
make migrate
```

### Step 5: Load the provided seed data

```bash
make seed
```

The supplied loader replaces only matching tenant, dataset, and source-file rows before reloading them. Re-running it does not duplicate those files or delete unrelated raw records. Use the assignment database for seeding and do not point the loader at important user data.

### Step 6: Start the API

```bash
make run
```

The API runs at:

`http://127.0.0.1:8000`

Interactive API documentation:

`http://127.0.0.1:8000/docs`

## 6. API Endpoints

All API routes use the following base path:

`/v1/tenants/{tenant}`

Every request requires the `X-Api-Key` header.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/suggestions` | Validate a schema suggestion |
| POST | `/suggestions/{id}/approve` | Approve a suggestion after corrections |
| GET | `/datasets/{dataset}/versions` | List schema versions |
| GET | `/datasets/{dataset}/versions/{n}` | Retrieve a specific version |
| POST | `/datasets/{dataset}/builds` | Start a clean-table build |
| GET | `/jobs/{id}` | Retrieve build job status |
| GET | `/datasets/{dataset}/rows` | Retrieve paginated clean rows |
| GET | `/datasets/{dataset}/rejected` | Retrieve rejected values |
| POST | `/joins/check` | Validate join safety |

Refer to `openapi.yaml` and `/docs` for request and response schemas.

## 7. Running Tests

Configure `TEST_DATABASE_URL` to point to a separate test database.

Run the complete test suite:

```bash
make test
```

The integration suite uses `schoolsync_test`. Public tests call the running service and write temporary `zz_` datasets into the database selected by `DATABASE_URL`; use a disposable, seeded assignment database for that suite, never a database containing important user data.

The test suite includes:

- Unit tests for validation rules.
- PostgreSQL integration tests.
- Public API tests.

Do not point test execution at a database containing important production data.

## 8. Performance

The Green Valley attendance dataset contains approximately 250,000 records.

In the development environment, the attendance build completed in approximately **35.72 seconds**, within the assignment's 60-second target.

## 9. Database Migrations

Database schema changes are managed through Alembic.

Check the current migration:

```bash
python -m alembic current
```

View available migration heads:

```bash
python -m alembic heads
```

Apply pending migrations:

```bash
make migrate
```

## 10. Architecture

The application separates responsibilities into distinct layers:

- **API layer:** HTTP endpoints, request validation and response handling.
- **Service layer:** Schema validation, version management, build orchestration and join checks.
- **Repository layer:** Database access and persistence.
- **Worker layer:** Clean-table build execution.
- **Database layer:** PostgreSQL tables and Alembic migrations.

The design uses database transactions, tenant-aware access and bulk data operations to support data integrity and performance.

## 11. Configuration and Security

- Store database credentials in environment variables.
- Keep `.env` out of version control.
- Use `.env.example` as the configuration template.
- Authenticate tenant requests using API keys.
- Keep tenant data isolated.
- Use parameterized database values and safely handle dynamic identifiers.

## 12. Assignment Scope

This project implements the SchoolSync Schema Registry and Clean-Table Service described in the Zenalyst Backend Engineering take-home assignment.

The optional zero-downtime activation and rollback feature is not included in the current implementation.

## 13. License

Created as a technical take-home assignment for evaluation purposes.
