# Demo Walkthrough Script (6 Minutes)

Target pacing: **5–7 minutes** total. Keep one browser tab on `/` (Landing Page), one tab on `/admin` (Admin Dashboard), and optionally an email inbox or terminal logs visible.

---

## 0:00 – 0:45 | Introduction & Landing Page
- **Open:** `http://127.0.0.1:8000/` (or your deployed Render URL).
- **Show:**
  - The navy-and-white landing page (`#0A1F44` hero, clear headline, and "Request a Callback" CTA).
  - The side-by-side workspace: AI Chatbot on the left, Lead Capture Form on the right, and the Featured Training Programs catalog below (powered by `app/knowledge_base.json`).
- **Say:**
  > "This is the AI-Powered Business Automation Assistant built with Python, FastAPI, SQLite, Jinja2, and Google Gemini. It gives visitors instant answers from our knowledge base, captures qualified leads, triggers an automated email workflow in the background, and lets staff manage everything from a protected admin dashboard."

---

## 0:45 – 2:00 | Chatbot Question & Grounded Retrieval
- **Action:** Click a quick prompt chip (e.g., *"Courses & Fees"*) or type: *"How much is the Applied AI & LLM Engineering course and are EMIs available?"*
- **Show:**
  - The typing indicator appears briefly while `POST /api/chat` runs.
  - The assistant replies with accurate INR fees and EMI details, formatted with line breaks, plus the `Source: Gemini AI` (or `Source: Knowledge Base` if running offline/without a key) label.
  - Ask a follow-up question like *"What is the refund policy?"* to show 6-message session history continuity.
- **Say:**
  > "Every question pulls the top 3–4 matching entries from `knowledge_base.json` by keyword scoring and injects them into Gemini's system prompt. If the Gemini API key is missing or hits a 404/429/5xx across fallbacks, it automatically drops back to deterministic knowledge-base answers without crashing."

---

## 2:00 – 3:15 | Lead Capture & Background Automation
- **Action:** Fill out the Lead Capture Form:
  - Name: `Priya Nair`
  - Email: your test email address
  - Phone: `+91 9876543210`
  - Program: `Applied AI & LLM Engineering`
  - Message: `Interested in the weekend batch.`
- **Action:** Click **Submit Inquiry**.
- **Show:**
  - Instant green confirmation banner (thanks to FastAPI `BackgroundTasks` running SMTP emails asynchronously).
  - Mention spam protections: Pydantic validation (10–15 digit phone, 2–80 char name), hidden honeypot field (`website`), and in-memory IP rate limiting (max 5 submissions/hour).
  - **If Gmail SMTP is configured:** Open inbox to show both the admin notification email and the automatic lead confirmation email.
  - **If SMTP is not configured:** Mention that the workflow safely logs both email steps as `skipped` without losing the lead.

---

## 3:15 – 4:45 | Admin Login, Dashboard, Status Update & CSV Export
- **Action:** Navigate to `/admin` (redirects to `/admin/login`).
- **Action:** Enter `ADMIN_PASSWORD` and click **Sign In**.
- **Show:**
  - The 4 KPI cards (`Total Leads`, `New Leads`, `Leads Today`, `Total Chats`) updated with the new lead and chat count.
  - Locate `Priya Nair` in the **Leads** table. Use the search box or status filter to demonstrate filtering.
  - Change `Priya Nair`'s status dropdown from `New` to `Contacted` (`PATCH /api/admin/leads/{id}`) and show the `New Leads` stat card decrement immediately.
  - Click **Export CSV** (`/api/admin/leads/export`) to download `leads_export.csv`.
  - Switch to the **Chat Logs** tab to show the stored session exchange, then switch to **Automation Logs** to show `save_lead` (`success`), `notify_admin`, and `send_confirmation` (`success` or `skipped`).

---

## 4:45 – 6:00 | Architecture & Code Walkthrough
- **Open:** `docs/architecture.svg` (or show the codebase structure).
- **Explain briefly:**
  - **Modular structure:** `config.py` (env-driven settings), `knowledge.py` (keyword scoring & fallback), `llm.py` (plain `httpx` Gemini calls + `GEMINI_MODEL_FALLBACKS`), `automation.py` (isolated SMTP steps), `database.py` (parameterized SQLite queries only), `auth.py` (signed `itsdangerous` `HttpOnly` cookie protecting `/api/admin/*`).
  - **Tests & Deployment:** `pytest` covers validation, honeypot, mocked LLM + fallback, automation logs, and 401 admin protection; `Dockerfile` and `render.yaml` make it one-click deployable on Render's free tier, with `/health` for uptime monitoring.
