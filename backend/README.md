# Backend Notes

This directory contains the Django backend for AI Penetration.

For full project documentation, setup, and usage, see the root `README.md`.

## Quick Start

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 0.0.0.0:5000
```

The frontend pages are served by Django at:

- `http://localhost:5000/`
- `http://localhost:5000/login/`
- `http://localhost:5000/signup/`
- `http://localhost:5000/dashboard.html`

## Main API Endpoints

- `GET /health/`
- `GET /api/auth/csrf`
- `GET /api/auth/session`
- `POST /api/auth/login`
- `POST /api/auth/signup`
- `POST /api/auth/logout`
- `GET /api/status`
- `POST /api/scan`
- `GET /api/scan/<task_id>`
- `DELETE /api/scan/<task_id>`
- `GET /api/history?limit=100`

## Supported Tools

- `nmap`
- `owaspzap`
- `sqlmap`
- `whatweb`

If a tool is unavailable, the backend falls back to simulation mode for that tool.

## Optional OpenAI Report

Set these environment variables to enable OpenAI-powered reporting:

```bash
export OPENAI_API_KEY="your_key_here"
export OPENAI_MODEL="gpt-4o-mini"
```

If no key is configured, a fallback report is generated automatically.
