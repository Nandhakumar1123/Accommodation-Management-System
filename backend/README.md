# Backend

FastAPI application package, SQLAlchemy database connectivity and sessions, Alembic migrations, and pytest suite.

## Create the PostgreSQL database

Install and start PostgreSQL, then connect to its administrative database in PowerShell:

```powershell
psql -h localhost -p 5432 -U postgres -d postgres
```

At the `psql` prompt, create a dedicated application role and database. `\password` prompts securely instead of placing a password in shell history:

```sql
CREATE ROLE accommodation_app WITH LOGIN;
\password accommodation_app
CREATE DATABASE accommodation_management OWNER accommodation_app;
```

Copy the template and edit `backend/.env` with the role password you set:

```powershell
Copy-Item .env.example .env
```

Set `DATABASE_URL` to `postgresql+psycopg://accommodation_app:URL_ENCODED_PASSWORD@localhost:5432/accommodation_management`. URL-encode special characters in the password. Credentials belong only in the ignored `.env` file or deployment secret store, never in source control or `alembic.ini`.

Generate a signing key locally with `py -c "import secrets; print(secrets.token_urlsafe(48))"` and put it in `JWT_SECRET_KEY` in `backend/.env`. Do not commit this key. `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` defaults to 30 and is limited to 1-1440 minutes.

## Install and run

Run commands from this directory. Create and activate a virtual environment, install dependencies, and start the API:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The API liveness check is `GET /api/health`. Database readiness is `GET /api/health/database`; it runs `SELECT 1`, returns `200` when connected, and a sanitized `503` when `DATABASE_URL` is missing or the database cannot be reached. Interactive API documentation is available at `http://localhost:8000/docs`.

## Authentication APIs

- `POST /api/auth/register` creates a Resident account. Public requests cannot set a role; extra fields are rejected.
- `POST /api/auth/login` verifies email and password and returns a short-lived bearer access token and public user data.
- `GET /api/auth/me` returns the authenticated, active user's public profile.
- `POST /api/auth/change-password` changes the authenticated user's password after verifying the current password.

Protected routers can use `get_current_active_user` and `require_roles(...)` from `app.api.dependencies`. Admin and Accommodation Manager account provisioning is intentionally not exposed through public registration.

## Migrations and tests

Run Alembic from this directory after configuring `.env`:

```powershell
alembic upgrade head
alembic current
```

The initial revision remains an empty baseline. The following `20261212_0002` revision creates only the `users` table. Apply it with `alembic upgrade head`; check with `alembic current`. Revert only that revision with `alembic downgrade 20261211_0001`. No building, room, bed, or accommodation-management tables are included. Run `pytest` for tests; auth route tests use isolated SQLite fixtures, and the PostgreSQL connectivity test runs when `DATABASE_URL` is set.