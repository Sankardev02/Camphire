# CampHire

CampHire is a web-based interview platform for student registration, login, phase-based assessment, answer evaluation, and administrator reporting.

The project contains two FastAPI backends and two plain HTML/CSS/JavaScript frontends:

- Student portal and interview API on port `8000`
- Admin portal and reporting API on port `8001`
- MySQL-compatible database named `camphire_interview`

## Features

### Students

- Register with a campus ID, registration number, department, specialization, and password
- Log in using a registration number and password
- View available interview phases
- Complete individual interview phases
- Submit objective and written answers
- Receive automatic or manual-evaluation status for submitted answers

### Administrators

- Log in with a protected admin account
- View all interview attempts
- Review student details and attempt status
- Generate interview reports
- View questions, submitted answers, scores, feedback, and summary totals

## Project Structure

```text
Camphire/
|-- backend/
|   |-- database.py       # Student API database configuration
|   `-- main.py           # Student authentication and interview API
|-- frontend/
|   `-- index.html        # Student portal
|-- Admin/
|   |-- backend/
|   |   |-- database.py   # Admin API database configuration
|   |   |-- main.py       # Admin authentication and reporting API
|   |   `-- create_admin.py
|   `-- frontend/
|       |-- login.html
|       |-- dashboard.html
|       `-- report.html
`-- README.md
```

## Technology Stack

- Python
- FastAPI
- Uvicorn
- MySQL or MariaDB
- PyMySQL
- Pydantic
- python-dotenv
- HTML, CSS, and JavaScript

## Prerequisites

- Python 3.10 or newer
- XAMPP or another MySQL/MariaDB installation
- A modern web browser

## Database Setup

Create a MySQL/MariaDB database named `camphire_interview`:

```sql
CREATE DATABASE camphire_interview;
```

The application expects tables such as:

- `students`
- `admin_users`
- `interview_config`
- `phase_settings`
- `questions`
- `interview_attempts`
- `interview_answers`

A SQL schema or seed script is not currently included in this repository. Use a compatible existing database or create/import a schema containing the columns used by the API modules before starting the application.

The default database connection uses:

```text
Host: localhost
User: root
Password: empty
Database: camphire_interview
```

The student backend can be configured with environment variables in a `.env` file inside `backend/`:

```env
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=
DB_NAME=camphire_interview
```

The admin backend currently uses the same defaults directly in `Admin/backend/database.py`. Update that file if MySQL credentials differ.

## Installation

Open PowerShell in the repository root.

Create and activate a virtual environment:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Install the required Python packages:

```powershell
python -m pip install fastapi "uvicorn[standard]" pymysql python-dotenv
```

## Running the Application

Start MySQL/MariaDB from XAMPP Control Panel.

### Student API

From the repository root:

```powershell
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

The API will be available at:

- <http://127.0.0.1:8000>
- Interactive docs: <http://127.0.0.1:8000/docs>

### Admin API

Open a second terminal and run:

```powershell
cd Admin\backend
uvicorn main:app --host 127.0.0.1 --port 8001 --reload
```

The API will be available at:

- <http://127.0.0.1:8001>
- Interactive docs: <http://127.0.0.1:8001/docs>

## Create an Admin Account

With MySQL running and the `admin_users` table available:

```powershell
cd Admin\backend
python create_admin.py
```

Enter an admin username and password when prompted. Passwords are stored as PBKDF2-SHA256 hashes.

## Opening the Frontends

Using XAMPP, place or confirm this project under `C:\xampp\htdocs\Camphire`, start Apache, and open:

- Student portal: <http://localhost/Camphire/frontend/>
- Admin login: <http://localhost/Camphire/Admin/frontend/login.html>

You can also open the HTML files through VS Code Live Server. The frontends expect the APIs at:

- Student API: `http://127.0.0.1:8000`
- Admin API: `http://127.0.0.1:8001`

## API Overview

### Student API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | API status |
| `POST` | `/student/register` | Register a student |
| `POST` | `/student/login` | Start a student session |
| `GET` | `/student/profile` | Get the authenticated student profile |
| `GET` | `/db-test` | Test the database connection |
| `GET` | `/phases` | List interview phases |
| `GET` | `/questions/{phase_number}` | Get public questions for a phase |
| `POST` | `/interview/start` | Create an interview attempt |
| `POST` | `/interview/{attempt_id}/submit` | Submit interview answers |

Student endpoints use bearer tokens returned by the login endpoint.

### Admin API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | API status |
| `GET` | `/admin/health` | Test the admin API database connection |
| `POST` | `/admin/login` | Start an admin session |
| `GET` | `/admin/interview-attempts` | List interview attempts |
| `GET` | `/admin/reports/{attempt_id}` | Get a detailed interview report |

Admin endpoints require a bearer token in the `Authorization` header.

## Authentication Notes

- Student and admin sessions are stored in memory.
- Restarting either backend clears all active sessions.
- Frontends store session tokens in browser storage.
- Sessions are intentionally separate for the student and admin APIs.
- This setup is suitable for local development, not production deployment. Before public deployment, move sessions to a durable store and use secure environment-based configuration.