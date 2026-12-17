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

### Demo account passwords

The three demo accounts (`anish@gmail.com`, `nandy@gmail.com`, `ravi@gmail.com`) get their passwords from `python -m app.seed_demo`, which reads them from `DEMO_ADMIN_PASSWORD`, `DEMO_MANAGER_PASSWORD`, and `DEMO_RESIDENT_PASSWORD` environment variables or hidden interactive prompts and never displays them. To reset only these passwords later, run:

```powershell
python -m app.reset_demo_passwords
```

It prompts for each role's password (or reads the same `DEMO_*_PASSWORD` variables), updates only the three demo accounts, keeps them active, and never prints or stores plaintext passwords.

### First Admin account

Public registration always creates a Resident and rejects role fields. To bootstrap the first Admin, an operator with access to the backend host and configured PostgreSQL connection runs this command from `backend/`:

```powershell
python -m app.bootstrap_admin
```

The command prompts interactively for the new Admin's name, email, and password; password input is hidden and confirmed. Use a unique email and a 12-128 character password. It creates a new account only if no Admin account exists, refuses to reuse any existing account email, and never promotes or edits an existing user. A PostgreSQL transaction-scoped advisory lock makes simultaneous bootstrap attempts safe. There is no public Admin-registration endpoint. After success, sign in on the existing login page using the email and password entered during the command. Do not put the password in command arguments, shell history, or source files.

The bootstrap command requires the application's `DATABASE_URL` to point to PostgreSQL. It does not print database credentials or passwords. It is intentionally a one-time bootstrap: if any Admin row already exists, including an inactive one, use that account or follow your organization's controlled account recovery procedure rather than rerunning bootstrap.

## Migrations and tests

Run Alembic from this directory after configuring `.env`:

```powershell
alembic upgrade head
alembic current
```

The migration chain includes authentication, properties, resident profiles, allocations, maintenance, and billing. Billing revisions `20261213_0008` through `20261213_0011` add charge-level payment allocation, manager/building access assignments, required/backfilled due dates, and due-date indexes after the existing `20261212_0007` billing revision. Earlier migrations are preserved. Run `alembic history`, `alembic upgrade head`, and `alembic current` to inspect and apply the full chain.

## Billing

The billing API is rooted at `/api/billing`. It supports effective-dated rent configurations, resident charges and statements, payment history, charge allocations, monthly summaries, and an explicitly invoked `POST /charges/generate-rent` operation. Rent uses actual calendar-month length and counts check-in and check-out dates inclusively. Money is stored as PostgreSQL `NUMERIC(12, 2)` and processed with Python `Decimal`.

Completed payments are allocated to one selected charge or distributed across the resident's oldest outstanding charges. Pending and failed payments remain in the history and do not reduce balances. Resident routes are scoped to the authenticated resident; charge/payment writes and rent configuration management are restricted by role dependencies. No dashboard request creates charges.

## Bed recommendations

The recommendation API provides `POST /api/recommendations/beds` for preference-based searches and `GET /api/recommendations/beds/{resident_id}` for a default search. Admins can request recommendations for any active resident. Accommodation Managers are limited to assigned buildings and residents in that scope; selecting an assigned building also authorizes recommendations for active residents being placed there. Residents can request recommendations only for their own profile.

Scores use configurable service-layer weights for building (30), room type (20), budget (20), occupancy (15), and requested amenities (15). The score is normalized across the applicable preferences and eligibility score; the response includes awarded/possible points, explanations, and mismatches. Available beds are screened against allocation overlap, check-in date, capacity, active maintenance, active building/room status, and the same gender-policy helper used by allocation workflows. Rent is read from the effective-dated billing configuration when available. Recommendations are calculated from current data and are not persisted; there is no new migration.

Run `python -m pytest -v` from this directory for backend tests. Authenticated API tests use isolated SQLite fixtures; PostgreSQL migration and row-lock behavior require a configured PostgreSQL database.

## Natural-language search

The read-only `POST /api/search/natural-language` endpoint accepts a plain-English query and optional page controls:

```json
{
  "query": "Show available beds in North House under 8000",
  "page": 1,
  "page_size": 20
}
```

Supported search intents are:

- Available beds, including building, room type, gender-policy, and monthly-rent filters (for example, `Find vacant single-sharing rooms`).
- Building or room occupancy, including thresholds and highest-occupancy ranking (for example, `Find rooms with more than 80% occupancy`).
- Resident allocation records (for example, `Show residents with active allocations`).
- Maintenance requests and statuses (for example, `Find residents with pending maintenance requests` or `Show maintenance requests assigned to Jordan Lee`).
- Outstanding charges and payment records (for example, `Show overdue rent payments`, `List all unpaid charges`, or `Find failed payments`).

A successful response includes `original_query`, `intent`, extracted `filters`, a human-readable `explanation`, `results`, `result_count`, `results_returned`, and pagination fields. Unsupported or ambiguous requests return an `unsupported` intent with a helpful explanation and no results. Invalid query/date/range input returns a validation error.

Example response:

```json
{
  "original_query": "Show available beds in North House under 8000",
  "intent": "available_beds",
  "filters": {
    "building_name": "North House",
    "room_type": null,
    "rent_limit": "8000"
  },
  "explanation": "Showing beds that match the availability, accommodation-policy, capacity, maintenance, and requested filters.",
  "results": [
    {
      "bed_id": 12,
      "building_name": "North House",
      "room_type": "Single",
      "monthly_rent": "7200.00",
      "availability": "Available"
    }
  ],
  "result_count": 1,
  "results_returned": 1,
  "page": 1,
  "page_size": 20,
  "pages": 1
}
```

Queries are parsed by deterministic rules into Pydantic-validated filters and executed through SQLAlchemy expressions and existing billing/maintenance services. User text is only used as bound filter values; SQL, table names, and column names are never accepted as executable input. Search is authenticated: Admins can search across the system, Accommodation Managers are scoped to assigned buildings, and Residents can search only their own resident, maintenance, and billing records. Sensitive emergency-contact, address, credential, token, payment-reference, and private description fields are not returned. Bed and occupancy searches are unavailable to Residents.

No LLM integration is enabled or required. There is no external API key or LLM configuration; a future parser implementation would need to remain behind a validated structured-query interface and preserve these database-enforced access controls.

The search feature reuses existing data and requires no database migration.

## AI operations

`POST /api/ai-operations/execute` accepts a plain-English command for all authenticated roles and an optional `confirmed` flag:

```json
{
  "query": "Generate monthly bills for North House",
  "confirmed": false,
  "page": 1,
  "page_size": 20
}
```

The response reports `status` (`completed`, `confirmation_required`, or `unsupported`), an `intent`, a human-readable `summary` and `message`, extracted `parameters`, read-only `results`, and `requires_confirmation`.

Commands are parsed by deterministic rules into validated intents — never generated SQL — and executed only through the existing property, allocation, billing, maintenance, occupancy, and recommendation services, so all capacity, availability, maintenance, and allocation-conflict checks still apply. Write operations return `confirmation_required` with a summary; resubmitting the same query with `confirmed: true` performs the change. Failures return clear messages and HTTP errors.

Supported commands include:

- Admin: create/update buildings, add rooms and beds, generate monthly bills, view unpaid bills and building occupancy, cancel allocations.
- Accommodation Manager: add rooms and beds in assigned buildings, update room details, find available beds, allocate beds, generate bills for assigned buildings, view maintenance requests.
- Resident: find beds within budget, request transfers, submit maintenance complaints, view rent and payment history, and request allocation cancellation.

Role guards mirror the existing APIs: Managers are limited to buildings in their billing assignments, Residents can only act on their own records, and creating buildings is Admin-only. All changes are recorded in the audit log through the existing audit pipeline. No database migration is required.

## Notifications

Authenticated users can view and update only their own in-app notifications:

- `GET /api/notifications?page=1&page_size=20&unread_only=false` returns a paginated inbox.
- `GET /api/notifications/unread-count` returns the current user's unread count.
- `PATCH /api/notifications/{id}/read` marks one owned notification as read. Other users' notification IDs return `404`.
- `PATCH /api/notifications/read-all` marks all of the current user's unread notifications as read.

The navigation bell loads the unread count on mount and window focus, and loads the first page when opened; it does not poll on a timer. It supports individual and bulk read actions and displays loading, empty, and API error states.

Notifications are recorded in the same database transaction as maintenance request creation/status changes, allocation creation/updates/check-in/check-out, and rent charge creation. Maintenance notices go to the reporter and relevant active Admins/building managers; allocation and rent notices go to the resident account. Reminders use the existing billing service's outstanding amounts and status calculations, skip paid or inactive-resident records, and use unique deduplication keys so repeat runs do not issue duplicate reminders.

No background scheduler is configured by the application. To send due-soon (within three days) and overdue rent notifications, configure a daily scheduler on the backend host to run from this directory:

```powershell
python -m app.notify_rent_reminders
```

The command requires the configured PostgreSQL `DATABASE_URL`; its output contains only counts, not resident credentials or payment secrets. It processes actual rent charges and creates in-app notifications only; it does not send email or SMS. Migration `20261214_0012` creates the notification table and indexes after `20261213_0011`; no existing migration was changed.

## Reports and analytics

The staff-only report APIs are available to Admins and Accommodation Managers:

- `GET /api/reports/occupancy` — current capacity, occupied/available beds, property comparisons, and actual monthly occupancy history.
- `GET /api/reports/residents` — registered/active resident totals, resident profiles, and allocation/check-in/check-out history.
- `GET /api/reports/financial` — rent collected, outstanding and overdue charge amounts, payment history, and property revenue.
- `GET /api/reports/maintenance` — request totals and status counts, property/category breakdowns, and monthly trends.
- `GET /api/reports/{occupancy|residents|financial|maintenance}/export.xlsx` — filtered Excel workbook for the selected report.

All report endpoints accept optional `start_date` and `end_date` ISO dates and `building_id`. The date range defaults to the preceding year through today and is limited to 36 calendar months. Relevant status filters are `resident_status` and `allocation_status` on resident reports; `charge_status` and `payment_status` on financial reports; and `status` on maintenance reports. Occupancy filters select monthly historical snapshots and cannot include future dates. Resident registration uses profile creation dates, allocation history includes allocations overlapping the selected interval, financial charge filters use due dates while collection and revenue use payment dates, and maintenance filters use request-reported dates.

Example request:

```http
GET /api/reports/financial?start_date=2026-01-01&end_date=2026-03-31&building_id=4&charge_status=Overdue
Authorization: Bearer <access-token>
```

The report page is available at `/reports` to Admins and Accommodation Managers. Its **Export Excel** action downloads an `.xlsx` workbook; **Export PDF** opens the browser print dialog, where the filtered report can be saved as PDF. Both actions use the currently applied filters. Reports use the existing occupancy service and billing/maintenance query services and do not write financial or occupancy records. Manager queries are restricted in the database to assigned buildings; report APIs reject Resident access. Resident reports return only the staff-facing profile fields needed for reporting, not addresses or emergency contacts.

No new tables, dependencies, seed data, or database migrations are required for reports and analytics.

## Occupancy forecasting

The staff-only occupancy API reuses the Building → Floor → Room → Bed hierarchy and allocation history. Admins and Accommodation Managers can call:

- `GET /api/occupancy/summary` for total registered bed capacity, currently occupied, available and unavailable beds, occupancy percentage, and per-building summaries.
- `GET /api/occupancy/forecast` for monthly actual history and the next three predicted months. Optional `date_from` and `date_to` parameters accept ISO dates; the range must be ordered, not include future dates, and cover no more than 36 calendar months.

Current occupancy includes only allocations with status `Active` whose check-in date has arrived and whose checkout date has not passed. Check-in and checkout dates are inclusive. Completed, cancelled, and expired allocations do not count as currently occupied. Historical snapshots count qualifying active allocations and completed allocations through their actual checkout date (or expected checkout date when no actual date is recorded); cancelled allocations are excluded. Missing months are returned as actual zero-occupancy snapshots. Only currently active buildings are included because the data model does not retain historical building-status changes; past bed capacity is based on registered beds whose creation date is on or before each snapshot.

Forecasts use the arithmetic mean of up to the three most recent actual monthly occupancy percentages. That same mean is carried forward for each of the next three calendar months; this is intentionally a simple baseline, not a seasonality-aware model. Forecast percentages and estimated occupied beds are `null` when the applicable capacity is zero. Empty properties and zero-capacity ranges return zero summary percentages without division by zero. No new tables, migrations, sample data, or forecasting dependencies are added.