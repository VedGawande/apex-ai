# AI-Powered Business Automation Assistant

A lightweight, 100% free-stack web application built with **Python 3.11, FastAPI, SQLite, Jinja2, and vanilla JavaScript**. It provides a business landing page with an AI customer-support chatbot (powered by the Google Gemini API with automatic keyword-retrieval fallback), a validated lead-capture form, a background email automation workflow, and a session-protected admin dashboard.

> **Note on Sample Data:** The catalog in `app/knowledge_base.json` (courses, INR fees, FAQs, and contact details for *Apex AI Academy*) is **sample data** created for demonstration. Update `BUSINESS_NAME` and `app/knowledge_base.json` to adapt it to any business.

---

## Features

1. **AI Customer Assistant (`POST /api/chat`)**
   - Grounded in `app/knowledge_base.json` using keyword-overlap scoring (top 3–4 relevant entries injected into the system prompt).
   - Retains the last 6 messages (3 exchanges) per `session_id` in `chat_logs`.
   - Calls Google Gemini via plain HTTPS (`httpx`) using `GEMINI_MODEL` and automatically tries comma-separated `GEMINI_MODEL_FALLBACKS` on HTTP `404`, `429`, or `5xx`.
   - Gracefully falls back to deterministic `knowledge_base` answers (`source: "knowledge_base"`) if `GEMINI_API_KEY` is missing or all models fail.
2. **Validated Lead Capture (`POST /api/leads`)**
   - Pydantic validation: name (2–80 chars), valid email, phone (10–15 digits), program dropdown from the knowledge base, message (max 1000 chars).
   - Spam protection via a hidden honeypot field (`website`) and an in-memory per-IP rate limiter (max 5 submissions/hour).
3. **SQLite Persistence (`data/app.db`)**
   - Automatically creates `data/app.db` and tables (`leads`, `chat_logs`, `automation_logs`) on startup using parameterized queries only.
4. **Background Automation Workflow**
   - Step 1: Saves the lead and logs `save_lead` as `success`.
   - Step 2 & 3 (FastAPI `BackgroundTasks`): Sends an admin notification email (`ADMIN_EMAIL`) and an automatic confirmation email to the lead via Gmail SMTP.
   - Step 4: Logs every step outcome (`success`, `failed`, or `skipped` when SMTP is unconfigured) in `automation_logs`. One failed step never blocks another or loses the lead.
5. **Admin Dashboard (`/admin`)**
   - Protected by `ADMIN_PASSWORD` and a signed `HttpOnly` cookie (`itsdangerous` + `SECRET_KEY`); all `/api/admin/*` routes return `401` when unauthenticated.
   - Live KPI cards (total leads, new leads, leads today, total chats), searchable/filterable leads table, inline status updates (`new`, `contacted`, `closed`), CSV export, and tabs for Chat Logs and Automation Logs.
6. **Free-Tier Deployment Ready**
   - Includes `Dockerfile`, `render.yaml`, and `GET /health` for uptime checks.

---

## Tech Stack

- **Backend:** Python 3.11, FastAPI, Uvicorn, Pydantic v2, httpx, itsdangerous
- **Frontend:** Jinja2 server-rendered templates, vanilla CSS (navy & white theme), vanilla JS (no build step)
- **Database:** SQLite (`sqlite3` standard library)
- **AI & Email:** Google Gemini REST API (`httpx`), Gmail SMTP (`smtplib` + `email.message`)
- **Testing:** `pytest` with FastAPI `TestClient`

---

## Architecture Summary

See [docs/architecture.svg](docs/architecture.svg) for the full data-flow diagram:

- **Browser UI** sends chat messages (`POST /api/chat`), lead inquiries (`POST /api/leads`), and authenticated admin requests (`/admin`, `/api/admin/*`) to **FastAPI**.
- **LLM Module (`app/llm.py`)** retrieves top matching entries from `app/knowledge.py`, queries **Gemini API** over HTTPS with fallback models, and drops back to `knowledge_base.json` if needed.
- **Automation Module (`app/automation.py`)** runs email notifications in a background task and records step results in **SQLite (`data/app.db`)**.

---

## Project Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── auth.py               # Signed session cookies & /api/admin/* guard
│   ├── automation.py         # SMTP notification workflow & audit logging
│   ├── config.py             # Environment variable settings loader
│   ├── database.py           # SQLite schema & parameterized queries
│   ├── knowledge.py          # JSON loader, keyword scoring & KB fallback
│   ├── knowledge_base.json   # Sample training academy data
│   ├── llm.py                # Gemini REST client + model fallbacks
│   ├── main.py               # FastAPI routes, rate limiter & error handler
│   └── models.py             # Pydantic request/response schemas
├── data/
│   └── .gitkeep
├── docs/
│   ├── architecture.svg      # Navy/white system architecture diagram
│   └── demo_script.md        # 5-7 minute walkthrough script
├── static/
│   ├── css/style.css         # Navy & white theme (responsive down to 360px)
│   └── js/
│       ├── admin.js          # Dashboard tabs, filters, status updates
│       └── chat.js           # Chat widget & lead form submission
├── templates/
│   ├── admin_dashboard.html
│   ├── admin_login.html
│   ├── base.html
│   └── index.html
├── tests/
│   ├── test_automation.py
│   ├── test_chat.py
│   └── test_leads.py
├── .env.example
├── .gitignore
├── Dockerfile
├── README.md
├── render.yaml
└── requirements.txt
```

---

## Local Setup

1. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to set `SECRET_KEY`, `ADMIN_PASSWORD`, and optionally `GEMINI_API_KEY` and Gmail SMTP credentials. The app runs cleanly even with `GEMINI_API_KEY` and SMTP left blank.

4. **Run the application**
   ```bash
   uvicorn app.main:app --reload
   ```
   Open:
   - Landing page: `http://127.0.0.1:8000/`
   - Admin dashboard: `http://127.0.0.1:8000/admin`
   - Health check: `http://127.0.0.1:8000/health`

---

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `BUSINESS_NAME` | No | `Apex AI Academy` | Business name shown in UI, emails, and LLM prompt |
| `SECRET_KEY` | Yes (prod) | dev fallback | Signing key for admin session cookies |
| `ADMIN_PASSWORD` | Yes | `admin123` | Password for `/admin/login` |
| `DATABASE_PATH` | No | `data/app.db` | Path to the SQLite database file |
| `GEMINI_API_KEY` | No | `""` | Google Gemini API key (uses KB fallback if empty) |
| `GEMINI_MODEL` | No | `""` | Primary Gemini model (e.g. `gemini-2.5-flash`) |
| `GEMINI_MODEL_FALLBACKS` | No | `""` | Comma-separated fallback models on 404/429/5xx |
| `SMTP_HOST` | No | `smtp.gmail.com` | SMTP server host |
| `SMTP_PORT` | No | `587` | SMTP server port (`587` STARTTLS or `465` SSL) |
| `SMTP_USER` | No | `""` | Gmail address used to authenticate SMTP |
| `SMTP_PASSWORD` | No | `""` | 16-character Gmail App Password |
| `ADMIN_EMAIL` | No | `""` | Recipient email for new lead notifications |
| `PORT` | No | `8000` | HTTP port bound by Docker/Render |

---

## Getting Free Credentials

### Free Gemini API Key
1. Sign in to [Google AI Studio](https://aistudio.google.com/) with a Google account.
2. Open **Get API key** → **Create API key**.
3. Copy the key into `GEMINI_API_KEY` in `.env` (no credit card needed for the free tier).

### Gmail App Password (Optional Email Automation)
1. Enable **2-Step Verification** on your Google Account.
2. Open Google Account → **Security** → **App passwords** (search "App passwords").
3. Generate a 16-character app password for "Mail".
4. Set `SMTP_USER` to your Gmail address, `SMTP_PASSWORD` to the 16-character app password, and `ADMIN_EMAIL` to the address that should receive lead alerts.

---

## Free Deployment on Render

1. Push this repository to GitHub (`.env` and `data/*.db` are ignored by `.gitignore`).
2. In the [Render Dashboard](https://dashboard.render.com/), choose **New → Blueprint** and connect your repository.
3. Render detects `render.yaml` and creates a **Free** Python 3.11 web service with `/health` monitoring.
4. Enter the `sync: false` secrets when prompted (`SECRET_KEY`, `ADMIN_PASSWORD`, and optional `GEMINI_API_KEY` / SMTP settings).
5. Click **Apply** to build and deploy.

### Docker Usage
```bash
docker build -t ai-business-assistant .
docker run -p 8000:8000 --env-file .env ai-business-assistant
```

---

## Usage Guide

- **Chatbot:** Visit `/`, type a question (or click a suggested chip), and see replies formatted with line breaks and their source (`Gemini AI` or `Knowledge Base`).
- **Lead Form:** Fill name, email, phone (10–15 digits), program interest, and optional message, then submit.
- **Admin Dashboard:** Visit `/admin`, log in with `ADMIN_PASSWORD`, search/filter leads, update lead statuses, export CSV, and inspect Chat Logs and Automation Logs.

---

## API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/` | Public | Landing page with chat widget and lead form |
| `GET` | `/health` | Public | Health check (`{"status": "ok"}`) |
| `POST` | `/api/chat` | Public | Chatbot endpoint with KB retrieval and Gemini/KB fallback |
| `POST` | `/api/leads` | Public | Validate, save lead, and queue background email steps |
| `GET` / `POST` | `/admin/login` | Public | Admin login page and cookie issuance |
| `POST` | `/admin/logout` | Admin | Clear session cookie |
| `GET` | `/admin` | Admin | Protected admin dashboard HTML |
| `GET` | `/api/admin/stats` | Admin | Dashboard KPI counts |
| `GET` | `/api/admin/leads` | Admin | List/search/filter leads |
| `PATCH` | `/api/admin/leads/{id}` | Admin | Update lead status (`new` / `contacted` / `closed`) |
| `GET` | `/api/admin/leads/export` | Admin | Export filtered leads as CSV |
| `GET` | `/api/admin/chats` | Admin | List recorded chat exchanges |
| `GET` | `/api/admin/automation-logs` | Admin | List automation step execution logs |

---

## Running Tests

```bash
pytest -v
```

---

## Known Limitations & Future Work

- **Ephemeral SQLite on Render Free Tier:** Render's free web service filesystem resets on redeploys or restarts. For durable production storage without paid disks, connect a free managed Postgres/Turso/Supabase database or attach a persistent disk.
- **Render Cold Starts:** Free-tier Render services spin down after 15 minutes of inactivity and take ~30–50 seconds on the first request; `/health` can be pinged by an uptime monitor.
- **In-Memory Rate Limiter:** The 5-requests/hour per-IP limiter resets on process restart and is per-worker; multi-worker deployments should back it with Redis.
- **Future Work:** Semantic embeddings for larger knowledge bases, webhook CRM integrations, and password-reset / multi-user RBAC for admins.
