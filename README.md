# AI Penetration

AI Penetration is a web-based security scanning platform that combines a Django backend, a static HTML/CSS/JavaScript frontend, and optional OpenAI-generated reporting.

The project provides:

- A public landing page at `/`
- Login and signup pages
- An authenticated dashboard for running scans
- Scan history storage per user
- AI or fallback plain-text security reports

The current supported scanners in code are:

- `nmap`
- `owaspzap`
- `sqlmap`
- `whatweb`

If a scanner is not installed or reachable, the backend falls back to a simulated result for that tool.

## Features

- Arabic-first responsive frontend with English localization support
- Session-based authentication
- Signup protected by an access code
- Per-user scan history
- Real or simulated tool execution depending on availability
- Optional OpenAI report generation
- Basic brute-force protection with `django-axes`
- Rate-limited API endpoints with Django REST Framework

## Tech Stack

- Frontend: HTML, CSS, JavaScript, Bootstrap, Chart.js
- Backend: Django 4.2, Django REST Framework
- Database:
  - Local default: SQLite
  - Docker setup: PostgreSQL
- Security tools: Nmap, OWASP ZAP, SQLMap, WhatWeb
- AI reporting: OpenAI API with fallback local report generation

## Project Structure

```text
.
├── index.html                 # Public landing page
├── dashboard.html             # Authenticated dashboard UI
├── css/                       # Frontend styles
├── js/                        # Frontend scripts
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── backend_api/           # Django project settings and URLs
│   └── scanner/               # App with models, views, services, tests
├── docker-compose.yml         # App + Postgres + ZAP
├── Q/windows_setup.txt        # Windows setup guide
└── Q&A.txt / Q/A.txt          # Notes and reference docs
```

## How It Works

1. A user signs up or logs in.
2. The dashboard sends requests to the Django backend on port `5000`.
3. The backend validates the target against an allowlist.
4. Selected tools run one by one in the background.
5. Results are saved in the `ScanTask` model.
6. A final report is generated using OpenAI if configured, otherwise a fallback report is returned.

## Safety Restrictions

This project intentionally blocks unauthorized public targets.

Allowed targets in the current code:

- `testphp.vulnweb.com`
- `testhtml5.vulnweb.com`
- `testasp.vulnweb.com`
- `testaspnet.vulnweb.com`
- `rest.vulnweb.com`
- `demo.testfire.net`
- `localhost`
- loopback IPs such as `127.0.0.1`
- private IP ranges such as:
  - `10.x.x.x`
  - `192.168.x.x`
  - `172.16.x.x` to `172.31.x.x`

Target validation lives in `backend/scanner/services.py`.

## Local Setup

### 1. Create a virtual environment

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
```

On Windows, see `Q/windows_setup.txt`.

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create `backend/.env`

Example:

```env
DJANGO_SECRET_KEY=local-dev-secret-key-change-this
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0
DB_ENGINE=django.db.backends.sqlite3
SIGNUP_ACCESS_CODE=penta12@
FRONTEND_ORIGINS=http://localhost:5000,http://127.0.0.1:5000
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
ZAP_API_URL=http://127.0.0.1:8080
ZAP_API_KEY=
WHATWEB_BINARY=whatweb
```

Notes:

- If `OPENAI_API_KEY` is empty, the backend generates a fallback report.
- `SIGNUP_ACCESS_CODE` defaults to `penta12@` if not overridden.
- SQLite is used automatically when `DB_ENGINE=django.db.backends.sqlite3`.

### 4. Apply migrations

```bash
python manage.py migrate
```

### 5. Run the server

```bash
python manage.py runserver 0.0.0.0:5000
```

Then open:

- `http://localhost:5000/` for the landing page
- `http://localhost:5000/login/` to sign in
- `http://localhost:5000/signup/` to create an account

## Docker Setup

The repository includes a `docker-compose.yml` that starts:

- Django app on port `5000`
- PostgreSQL
- OWASP ZAP on port `8080`

Run:

```bash
docker compose up --build
```

Docker environment uses PostgreSQL by default and points the app to the ZAP container using:

- `DB_ENGINE=django.db.backends.postgresql`
- `ZAP_API_URL=http://zap:8080`

## Tool Availability

The backend checks tool availability at runtime:

- `nmap`: binary lookup
- `sqlmap`: binary lookup
- `whatweb`: binary lookup using `WHATWEB_BINARY`
- `owaspzap`: API reachability check against `ZAP_API_URL`

If a tool is offline, the system still works by using a simulated scan for that tool.

## Scan Modes

Supported scan speeds:

- `fast`
- `normal`
- `slow`

The frontend dashboard exposes these options when creating a scan.

## Authentication Flow

- Login and signup pages are served by Django templates
- The dashboard requires authentication
- The API uses session authentication
- CSRF protection is enabled for state-changing requests

Security-related backend settings include:

- `django-axes` lockout after repeated failures
- DRF throttle limits for anonymous and authenticated requests

## API Endpoints

### Public or auth-related

- `GET /health/`
- `GET /api/auth/csrf`
- `GET /api/auth/session`
- `POST /api/auth/login`
- `POST /api/auth/signup`
- `POST /api/auth/logout`

### Authenticated scan endpoints

- `GET /api/`
- `GET /api/status`
- `POST /api/scan`
- `GET /api/scan/<task_id>`
- `DELETE /api/scan/<task_id>`
- `GET /api/history?limit=100`

## Example Scan Request

```json
{
  "target": "testphp.vulnweb.com",
  "tools": ["nmap", "owaspzap", "sqlmap", "whatweb"],
  "scan_type": "normal"
}
```

## Data Stored Per Scan

Each `ScanTask` stores:

- generated `task_id`
- target
- selected tools
- scan type
- status and progress
- raw and parsed results
- error text if any
- AI report
- timestamps
- related user

## Frontend Notes

- The frontend is served through Django routes, even though the pages are plain HTML files.
- JavaScript attempts to resolve the backend automatically on port `5000`.
- Main frontend files:
  - `index.html`
  - `dashboard.html`
  - `js/js.js`
  - `js/auth.js`
  - `js/i18n.js`

## Running Tests

From the `backend/` directory:

```bash
python manage.py test
```

## Troubleshooting

- `owaspzap` shows offline:
  - Make sure ZAP is running and reachable at `ZAP_API_URL`
- `whatweb` shows offline:
  - Install WhatWeb and ensure the binary name matches `WHATWEB_BINARY`
- `sqlmap` or `nmap` show offline:
  - Install the missing tool on the host system
- Signup fails:
  - Confirm the provided access code matches `SIGNUP_ACCESS_CODE`
- OpenAI report is missing:
  - Set a valid `OPENAI_API_KEY`, otherwise fallback reporting is used

## Important Notes

- This project is intended for authorized testing, educational use, and internal lab environments.
- Do not use it against systems you do not own or have permission to assess.
- The root README reflects the current repository behavior more accurately than older backend-only notes.
