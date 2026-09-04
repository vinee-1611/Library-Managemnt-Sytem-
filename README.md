# College Library Management System

A complete, production-ready digital library management system built with **Python, Flask, and SQLAlchemy**. Features barcode-based book identification, student ID card scanning, automated due-date reminders, email/SMS notifications, bulk imports, and a daily AI newsletter.

---

## Quick Start

```bash
git clone <repo-url>
cd library-management-system

python -m venv venv
```

**Windows:**
```bash
venv\Scripts\activate
```

**macOS / Linux:**
```bash
source venv/bin/activate
```

Install dependencies and run:
```bash
pip install -r requirements.txt
python app.py
```

Open **http://localhost:5000** in your browser.

---

## Demo Credentials

The app auto-seeds demo data in development only (never in production).

| Role      | Username   | Password   |
|-----------|------------|------------|
| Admin     | `admin`    | `admin123` |
| Librarian | `librarian`| `library123` |
| Student   | `RN001`    | `STU001`   |

> Students log in using their **roll number** as username and **student ID** as the initial password.

To disable demo data in development:
```bash
set SEED_DEMO=0      # Windows
export SEED_DEMO=0   # mac/Linux
```

---

## Environment Variables

Copy `.env.example` to `.env` (optional for local dev) and set values:

| Variable | Purpose |
|----------|---------|
| `SECRET_KEY` | Flask session encryption secret |
| `DATABASE_URL` | SQLAlchemy connection string (SQLite default, PostgreSQL in production) |
| `HOST` / `PORT` | Server bind address / port (default `0.0.0.0:5000`) |
| `MAIL_SERVER` / `MAIL_PORT` | SMTP server |
| `MAIL_USERNAME` / `MAIL_PASSWORD` | SMTP credentials (Gmail app password recommended) |
| `MAIL_FROM` | Sender email address |
| `SMS_PROVIDER` | `twilio`, `generic`, etc. (empty = SMS disabled) |
| `SMS_API_KEY` / `SMS_API_SECRET` | SMS provider credentials |
| `SMS_SENDER_ID` | Sender ID / Twilio number |
| `NEWS_API_KEY` | NewsAPI.org key for the AI newsletter (optional; RSS fallback included) |
| `OPENAI_API_KEY` | Optional reserved for future AI features |

> **Never commit real credentials.** Use `.env.example` as a template and a real `.env` locally (gitignored).

---

## Key Features

### Barcode-Based Workflow
- Every physical book copy has a **unique barcode** (`BOOK-<CODE>-0001`, `0002`, …).
- **Issue Book:** Scan student ID → student details appear → scan book barcode → book details appear → set due date → confirm. Uses a real-time AJAX lookup.
- **Return Book:** Scan book barcode → loan + overdue fine displayed → confirm return.
- Works with common USB barcode scanners that behave as keyboard input (just type the code into the scan field).
- Printable barcode labels via **python-barcode** (Code128).

### Automation & Notifications
- **Due-date reminders** (configurable days before due) and **overdue detection** run as scheduled jobs (see `scheduled_jobs/`). Compatible with Render Cron Jobs.
- Email via SMTP using professional HTML templates.
- SMS via a provider-agnostic abstraction (`SMSProviderFactory`) — plug in Twilio or any Indian SMS gateway via environment variables.
- Every notification is logged (student, type, channel, status, failure reason).

### Imports
- **Students:** bulk CSV/Excel import with duplicate detection, auto-created login accounts, and a full import summary.
- **Books:** bulk CSV/Excel import of titles, authors, barcodes, copies, and shelf locations.
- Every import is recorded in **Import History** with an error report.

### Student Portal
- New students can **self-register** via the **Sign Up** link on the login page. Signup first sends a **mandatory email OTP** to the provided address, and the account is created only after the code is verified (so the email must actually be reachable).
- Search the catalog (title, author, ISBN, code, subject — case-insensitive, partial match).
- View book availability and details.
- Track currently borrowed, returned, and overdue books.
- View fines/dues and request extensions.
- Read the daily **AI newsletter** and receive notifications.

### Admin / Librarian
- Dashboard with real database statistics (books, copies, students, issues, returns, dues).
- Book management (add / edit / archive / copies / barcodes).
- Student management (view, edit, activate/deactivate).
- Issue / return / transactions / overdue / dues / extension approvals.
- Bulk imports, reports (books, students, transactions, financial), CSV export.
- Notification broadcasting and a full **audit log**.

---

## Featured Modules

- **Books & Physical Copies** — a title can have many copies; each copy has its own barcode.
- **Loans** — issue date, due date, return date, status (`issued`/`overdue`/`returned`/`lost`/`damaged`).
- **Fines** — configurable per-day fine, maximum fine, and grace period. Statuses: pending / paid / waived.
- **Extensions** — students request, librarians approve/reject; new due date is recorded.
- **AI Newsletter** — retrieves current AI news from NewsAPI and/or RSS feeds, deduplicates by URL, stores articles, supports manual refresh and feature/hide controls.

---

## Project Structure

```
library-management-system/
├── app.py                  # Entry point (python app.py)
├── requirements.txt
├── Procfile                # gunicorn app:app
├── runtime.txt             # python-3.11.0
├── render.yaml             # Render deployment config
├── .env.example
├── config/                 # Flask configuration
├── models/                 # SQLAlchemy models
├── routes/                 # Blueprints (auth, student, books, students, transactions, librarian, main)
├── services/               # barcode, email, sms, notification, newsletter, import, csrf
├── scheduled_jobs/         # reminders, overdue calc, newsletter update
├── templates/              # auth / student / admin / errors / email
├── static/                 # css / js
└── tests/                  # automated test suite
```

---

## Configuration & Library Rules

All rules are stored in the database and editable under **Settings** (admin):

- Library name
- Default loan period (days)
- Maximum books per student
- Reminder before due (days)
- Fine per overdue day
- Maximum fine
- Grace period
- Email / SMS / newsletter toggles

---

## Running the Scheduled Jobs

For automatic reminders and overdue detection in production, schedule the runner (e.g. Render Cron Job):

```bash
python scheduled_jobs/runner.py
```

This executes:
- Due-date reminder emails
- Overdue status calculation
- AI newsletter refresh

---

## Tests

Run the automated test suite:

```bash
python -m unittest tests.test_app -v
```

Covers authentication, book/student imports, the full issue→return flow, duplicate-issue prevention, overdue/fine logic, and the newsletter refresh.

---

## Deployment on Render

1. **Create a new Web Service** and point it at this repo.
2. **Build Command:** `pip install -r requirements.txt`
3. **Start Command:** `gunicorn app:app`
4. **Add a PostgreSQL database** and set `DATABASE_URL` (Render auto-provides it via `render.yaml`).
5. Add environment variables: `SECRET_KEY`, `MAIL_*`, `SMS_*`, `NEWS_API_KEY`, and `FLASK_ENV=production`.

`render.yaml`, `Procfile`, and `runtime.txt` are included for automated provisioning.

> Production uses PostgreSQL automatically via `DATABASE_URL` and does **not** seed demo data.

---

## Security

- Passwords hashed with Werkzeug (never plain text).
- Mandatory email OTP verification (6-digit, time-limited) for student self-registration — account creation is blocked until the emailed code is verified.
- CSRF protection on all POST forms.
- Role-based authorization (super admin / librarian / student).
- Environment variables for all secrets; no hard-coded credentials.
- Secure server-side validation for file uploads (extension, size) and inputs.
- Human-friendly error pages (400/401/403/404/500) — no stack traces in production.

---

## Manual QA Checklist

- [ ] Homepage loads and search works
- [ ] Admin / student login and logout
- [ ] Student search, book details, account, dues
- [ ] Book catalog management (add / edit / copies / barcode print)
- [ ] Student management and imports
- [ ] Issue → return flow (with duplicate-issue prevention)
- [ ] Overdue & fine calculation, dues status updates
- [ ] Extension request → approve/reject
- [ ] Email / SMS notification architecture
- [ ] AI newsletter fetch, deduplicate, display, refresh
- [ ] Reports and CSV export
- [ ] Audit logs, settings, import history
- [ ] Responsive, minimal, accessible UI
- [ ] `python app.py` launches successfully