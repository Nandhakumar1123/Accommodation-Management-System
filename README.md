# Accommodation Management System

A full-stack accommodation operations application. The repository is split into an independently runnable React frontend and FastAPI backend, with property, resident, allocation, maintenance, billing, smart bed recommendation, natural-language search, occupancy forecasting, reports and analytics, and in-app notifications.

## Requirements

- Node.js 20.19+ and npm
- Python 3.10+
- PostgreSQL for future database-backed features and migrations
# 🏢 Accommodation Management System

**A Full-Stack Web Application for Smart Employee Accommodation Management**

The Accommodation Management System is a centralized web-based platform designed to simplify employee accommodation operations. It helps organizations manage properties, buildings, rooms, beds, residents, allocations, maintenance requests, rent, and billing through a single application.

The system provides role-based access, accommodation recommendations, natural-language search, notifications, and audit tracking to improve operational efficiency and transparency.

---

## 📌 Table of Contents

- Project Overview
- System Architecture
- Technology Stack
- Key Features
- User Roles
- Project Structure
- Installation and Setup
- Running the Application
- API Documentation
- Testing
- Security
- Future Enhancements
- Author

---

## 🎯 Project Overview

Managing employee accommodation across multiple buildings, floors, rooms, and beds can be challenging when operations are handled manually.

This project provides a centralized solution to automate and streamline accommodation management.

The platform enables administrators and accommodation managers to monitor occupancy, allocate beds, manage residents, handle maintenance requests, and maintain rent and billing information.

It also provides accommodation recommendations and controlled natural-language search to help users retrieve relevant information efficiently.

### Main Objectives

- Digitize employee accommodation operations.
- Simplify room and bed allocation.
- Improve visibility into accommodation availability and occupancy.
- Streamline maintenance and billing workflows.
- Provide secure, role-based access.
- Support better accommodation decisions through recommendations and search.

---

## 🏗️ System Architecture

The following diagram illustrates the overall architecture and interaction between the frontend, backend, business logic, and database layers.

![Accommodation Management System Architecture](./Architecture%20diagram.png)

### Architecture Overview

| Layer | Technology | Responsibility |
|---|---|---|
| Presentation Layer | React + Vite | User interface and application workflows |
| API Layer | FastAPI | REST API endpoints and request processing |
| Authentication | JWT | Authentication and role-based access |
| Business Logic | Python | Accommodation operations and business rules |
| Data Access Layer | SQLAlchemy | ORM and database interaction |
| Database Layer | PostgreSQL | Persistent application data |
| Database Migrations | Alembic | Database schema version management |

---

## 🛠️ Technology Stack

### Frontend
- React
- Vite
- JavaScript
- Axios
- React Router

### Backend
- Python
- FastAPI
- SQLAlchemy
- Pydantic
- JWT Authentication
- Alembic

### Database
- PostgreSQL

### Development and Testing Tools
- Visual Studio Code
- Git and GitHub
- Postman
- Swagger UI
- Pytest
- npm

---

## ✨ Key Features

### 1. Property and Room Management
- Manage multiple accommodation properties and buildings.
- Organize buildings into floors.
- Create and manage rooms.
- Maintain bed-level accommodation records.
- Track room capacity and occupancy.

### 2. Resident Management
- Register and manage resident profiles.
- Maintain resident accommodation information.
- View resident details and allocation history.
- Support resident onboarding workflows.

### 3. Accommodation Allocation
- Allocate residents to available beds.
- Track check-in and expected checkout dates.
- Transfer residents between accommodations.
- Cancel allocations.
- Prevent conflicting active bed allocations.

### 4. Maintenance Management
- Submit maintenance requests.
- Assign requests to accommodation managers.
- Track maintenance progress and status.
- Identify rooms with open maintenance requests.

### 5. Rent and Billing Management
- Configure effective-dated rent rates.
- Maintain rent-related billing records.
- Support prorated rent calculations.
- Track billing information.

### 6. Accommodation Recommendations
- Identify suitable accommodation options.
- Recommend available beds based on accommodation requirements.
- Consider room availability and maintenance status.

### 7. Natural Language Search
- Search accommodation information using natural-language queries.
- Retrieve relevant accommodation and resident information.
- Apply access restrictions to search operations.
- Support controlled search without unrestricted database query generation.

### 8. Notifications and Audit Logs
- Maintain application notifications.
- Record important system activities.
- Track operational changes through audit history.
- Improve accountability and traceability.

---

## 👥 User Roles

The application supports three primary user roles.

| Role | Access and Responsibilities |
|---|---|
| Admin | Overall system administration, user management, properties, and operational oversight |
| Accommodation Manager | Manages assigned buildings, residents, allocations, maintenance, and related operations |
| Resident | Views personal accommodation information and accesses permitted resident services |

Role-based authorization ensures that users can access only the operations permitted for their role.

---

## 📂 Project Structure

```text
Accommodation-Management-System/
│
├── backend/
│   ├── app/
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   ├── alembic.ini
│   └── .env.example
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── .env.example
│
├── .github/
├── Architecture diagram.png
├── AGENTS.md
├── .env.example
├── .gitignore
└── README.md
```

---

## ⚙️ Installation and Setup

### Prerequisites

Make sure the following tools are installed:

- Python 3.10 or later (compatible with project dependencies)
- Node.js and npm
- PostgreSQL
- Git

### Step 1: Clone the Repository

```bash
git clone https://github.com/Nandhakumar1123/Accommodation-Management-System.git
```

Navigate to the project directory:

```bash
cd Accommodation-Management-System
```

### Step 2: Backend Setup

Navigate to the backend:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate the virtual environment on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Install the dependencies:

```bash
pip install -r requirements.txt
```

### Step 3: Configure Environment Variables

Create the backend environment file:

```powershell
Copy-Item .env.example .env
```

Configure the required environment variables, including:

- PostgreSQL database connection.
- JWT secret key.
- Application configuration.

Use a secure JWT secret of at least 32 bytes.

**Important:** Never commit `.env` files, passwords, database credentials, or secret keys to GitHub.

### Step 4: Database Configuration

Create a PostgreSQL database for the application.

Configure the database connection in the backend `.env` file.

Run database migrations:

```bash
alembic upgrade head
```

### Step 5: Bootstrap the Initial Administrator

After configuring the database and applying migrations, run:

```bash
python -m app.bootstrap_admin
```

Follow the instructions to create the initial administrator account.

### Step 6: Start the Backend

```bash
python -m uvicorn app.main:app --reload
```

Backend server:

`http://localhost:8000`

### Step 7: Frontend Setup

Open another terminal and navigate to the project root:

```bash
cd Accommodation-Management-System/frontend
```

Install dependencies:

```bash
npm install
```

Configure the frontend environment variables using its `.env.example`, if required.

Start the frontend:

```bash
npm run dev
```

Frontend application:

`http://localhost:5173`

---

## 📡 API Documentation

The backend uses FastAPI to expose RESTful APIs.

Once the backend is running, access the interactive Swagger documentation:

**Swagger UI:** http://localhost:8000/docs

**ReDoc:** http://localhost:8000/redoc

These interfaces allow developers to explore available API endpoints and test requests.

---

## 🧪 Testing

### Backend Testing

Navigate to the backend directory, activate the virtual environment, and execute:

```bash
pytest
```

### Frontend Testing

Navigate to the frontend directory.

Check available scripts:

```bash
npm run
```

Execute the test script configured in `package.json`.

---

## 🔐 Security and Reliability

The application incorporates the following security and reliability practices:

- JWT-based authentication.
- Role-based access control.
- Protected API endpoints.
- Environment-based configuration.
- Input validation using Pydantic.
- Database transaction management.
- Database version control using Alembic.
- Audit logging for important system activities.
- Restricted access to resident and manager operations.

---

## 🚀 Future Enhancements

Potential future improvements include:

- Advanced accommodation analytics and dashboards.
- Automated rent generation and billing schedules.
- Email and SMS notifications.
- Enhanced recommendation algorithms.
- Advanced occupancy and maintenance reports.
- Integration with external HR and employee management systems.
- Exportable reports and management summaries.

---

## 👨‍💻 Author

**Nandhakumar Duraisamy**

Computer Science and Engineering

Coimbatore Institute of Technology

GitHub: [@Nandhakumar1123](https://github.com/Nandhakumar1123)

### Project Repository

[Accommodation Management System](https://github.com/Nandhakumar1123/Accommodation-Management-System)

---

## 📄 License

This project is developed for educational and software engineering purposes. An appropriate open-source license should be added before external reuse or redistribution.
## Start the backend

In PowerShell, from the repository root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`; liveness is `http://localhost:8000/api/health`, database readiness is `http://localhost:8000/api/health/database`, and interactive docs are at `/docs`. Create the PostgreSQL role/database and set `DATABASE_URL` plus a generated `JWT_SECRET_KEY` in `backend/.env`; see [backend/README.md](backend/README.md). The liveness route does not require PostgreSQL.

## Start the frontend

Open a second terminal at the repository root:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Vite prints the local URL, normally `http://localhost:5173`. The home page requests the backend health endpoint. Set `VITE_API_BASE_URL` in `frontend/.env` if the API uses a different address.

## Secure demo setup

From `backend/`, configure the demo passwords as environment variables or enter them interactively:

```powershell
python -m app.seed_demo
```

The setup is repeat-safe and creates or updates these demo accounts:

| Role | Name | Email | Mobile |
|---|---|---|---|
| Admin | Anish | anish@gmail.com | 9067903478 |
| Accommodation Manager | Nandy | nandy@gmail.com | 6389002356 |
| Resident (Employee) | Ravi | ravi@gmail.com | 789030089 |

Passwords are read from environment variables or hidden interactive prompts. They are hashed with Argon2, are never written to source files, and are not printed by the setup command. Store local demo passwords in `backend/.env` only if they are included in your environment loader as `DEMO_*_PASSWORD` variables. Do not commit `backend/.env`. To reset only the three demo passwords later, run `python -m app.reset_demo_passwords` from `backend/`; it uses the same secure prompts and never displays passwords.

## Tests and build

Run backend tests from `backend/` with `pytest`. Run frontend tests and a production build from `frontend/` with:

```powershell
npm test
npm run build
```

## Project map

```text
frontend/
	src/
		assets/       Local images, icons, and static assets
		components/   Reusable UI components
		contexts/     Shared React providers and app-wide state
		hooks/        Reusable React hooks; includes the backend health hook
		layouts/      Shared page framing and navigation
		pages/        Route-level screens and their tests
		services/     Axios client and API request functions
		test/         Vitest setup and shared frontend test support
	.env.example    Frontend API base URL template
	.gitignore      Frontend build and local environment exclusions
	index.html      Vite document entry point and page metadata
	package.json    Frontend dependencies and npm scripts
	vite.config.js  React, Tailwind, and Vitest configuration
backend/
	app/
		api/routers/  FastAPI endpoint modules; health route lives here
		core/         Environment-backed application settings
		database/     SQLAlchemy base, engine, and session dependency
		models/       SQLAlchemy model package for future domain entities
		repositories/ Data-access abstractions for future features
		schemas/      Pydantic request/response types
		services/     Application/business logic layer for future features
		main.py       FastAPI app creation, CORS, and router registration
	migrations/     Alembic environment and revision directory
	tests/          Pytest backend tests
	.env.example    Backend and PostgreSQL settings template
	alembic.ini     Alembic migration configuration
	pytest.ini      Pytest discovery and import-path settings
	requirements.txt Python runtime and test dependencies
.gitignore        Shared Python, Node, build, and local-env exclusions
README.md         Setup, run, test, and directory guide
```

Important implementation files: `frontend/src/App.jsx` defines routes; `frontend/src/pages/HomePage.jsx` shows API connectivity; `frontend/src/hooks/useBackendHealth.js` handles loading, failure, and retry states; `frontend/src/services/apiClient.js` configures Axios. On the backend, `backend/app/main.py` creates the FastAPI app, `backend/app/api/routers/health.py` implements `GET /api/health`, `backend/app/core/config.py` loads settings, and `backend/app/database/session.py` provides SQLAlchemy sessions. `backend/migrations/env.py` connects Alembic to the model metadata. The health endpoint deliberately does not require PostgreSQL so the starter can boot before domain tables exist.

Authentication adds `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, and `POST /api/auth/change-password`. Public registration creates Residents only; role guards are provided for future admin/manager endpoints. Passwords use Argon2 and JWT signing uses the private `JWT_SECRET_KEY` setting.

The first Admin account is provisioned only through the controlled backend-host command `python -m app.bootstrap_admin` (run from `backend/`). It securely prompts for credentials, refuses to run if an Admin exists, and never promotes an existing account. See [backend/README.md](backend/README.md#first-admin-account) for the procedure.

Billing supports effective-dated rent rates, prorated and generated monthly rent, additional resident charges, charge-level payment allocations, statements, and role-scoped billing views. Monthly rent generation is an explicit, repeat-safe API operation; dashboard reads never create financial records. See [backend/README.md](backend/README.md#billing) for billing conventions and migration details.

Smart bed recommendations score eligible beds against resident preferences and effective rent, with explanations for matches and mismatches. Recommendations reuse the property, allocation, maintenance, resident, and billing data already in the system and do not require a database migration. Admins have global access, managers are restricted by their assigned building scope, and Residents may request recommendations only for themselves. See [backend/README.md](backend/README.md#bed-recommendations) for API and scoring details.

Natural-language search supports plain-English queries for available beds, building/room occupancy, resident allocations, maintenance requests, and outstanding billing. It parses queries into validated filters and parameterized SQLAlchemy queries; it does not generate or execute SQL and requires no external LLM API key. Residents are restricted to their own resident, maintenance, and billing records; managers are limited to assigned buildings. See [backend/README.md](backend/README.md#natural-language-search) for supported queries and the API contract.

AI Operations (`/ai-operations`) provides a unified natural-language interface for all three roles. It parses plain-English commands into validated intents and parameters, never generates SQL, and executes only through the existing authenticated services. Read-only commands (bed search, unpaid bills, occupancy, maintenance lists, rent and payment history) run immediately; data changes (buildings, rooms, allocations, bills, maintenance requests) return a confirmation summary first and only execute after the user confirms. Admins have global scope, Accommodation Managers are limited to their assigned buildings, and Residents can only act on their own records. Unsupported commands are reported clearly. See [backend/README.md](backend/README.md#ai-operations) for supported commands and the API contract.

Occupancy forecasting provides staff-only capacity and occupancy summaries, actual monthly history, building comparisons, and a transparent three-month moving-average forecast. It uses recorded allocation status and inclusive check-in/check-out dates, excludes cancelled and expired allocations from current occupancy, and does not add occupancy tables or fake data. See [backend/README.md](backend/README.md#occupancy-forecasting) for API details and forecasting assumptions.

Reports and analytics provide staff-only occupancy, resident/allocation, financial, and maintenance reports with date, property, and relevant status filters. Excel workbooks use the selected filters; PDF export opens the browser print dialog so the visible, filtered report can be saved as PDF. Accommodation Managers see only buildings assigned to them, and Residents cannot access report APIs or the reports page. The module reuses existing records and adds no migration.

Notifications provide an authenticated, user-scoped inbox and unread count in the navigation bar. Maintenance request creation and status changes, allocation changes/check-in/check-out, and rent charge creation create in-app notifications in the same transaction. Due-soon and overdue rent reminders are idempotent and can be processed by a daily server scheduler with `python -m app.notify_rent_reminders` from `backend/`; no scheduler, email, or SMS provider is configured by default. See [backend/README.md](backend/README.md#notifications) for the API, triggers, and scheduling details. Migration `20261214_0012` adds the notification table.

The `.env.example` files are safe local configuration templates. Copy them to `.env` and set machine-specific values; `.env` files are ignored by Git.
