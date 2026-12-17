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
