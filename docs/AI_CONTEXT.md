# Family Budget - Project Context

This is the Single Source of Truth for the project's architecture, data model, and business logic. All AI agents should refer to this file first.

## Tech Stack
- **Backend:** FastAPI (Python 3.10+) + SQLite
- **Frontend:** Jinja2 templates + TailwindCSS (via CDN) + Lucide icons
- **Auth:** Session-based with PBKDF2 password hashing (server-side sessions)
- **Database:** SQLite in `data/budget.db`

## Core Data Model (SQLite)
- `users`: `id`, `username`, `password_hash`, `salt`, `email`, `last_login`
- `income`: `id`, `user_id`, `person`, `amount`, `frequency` (monthly, quarterly, semi-annual, yearly)
- `expenses`: `id`, `user_id`, `category_id`, `name`, `amount`, `frequency`
- `categories`: `id`, `user_id`, `name`, `icon` (Lucide icon names)
- `password_reset_tokens`: `user_id`, `token_hash`, `expires_at`

## Endpoints

| Route | Description |
|-------|-------------|
| `/budget/` | Dashboard (Overview) |
| `/budget/login` | Login page |
| `/budget/register` | User registration |
| `/budget/demo` | Demo mode (Read-only constants in `src/database.py`) |
| `/budget/expenses` | Expense management |
| `/budget/income` | Income management (Dynamic sources) |
| `/budget/categories` | Category management |
| `/budget/goals` | Private loans and savings overview |
| `/budget/goals/{id}` | Ledger details, history and corrections |
| `/budget/settings` | Account settings |
| `/budget/om` | User guide & info |

## Architecture Decisions (ADRs)

- **Password Hashing:** PBKDF2-HMAC-SHA256 with 600k iterations (OWASP 2023). Uses stdlib `hashlib` to avoid C-extensions.
- **Sessions:** Server-side sessions in `data/sessions.json`. Tokens are SHA-256 hashed. Cookies: `httponly`, `secure`, `samesite=lax`.
- **Database Access:** Direct SQLite with `sqlite3.Row` factory for dict-like access. No ORM.
- **User Isolation:** EVERY query must include `user_id` in the `WHERE` clause.
- **Frontend:** Server-Side Rendering (SSR). No JavaScript build step. Minimal JS for modals.
- **Formatting:** Amounts use Danish formatting (`25.000,50 kr.`). All UI text is in Danish.

## Key Logic Patterns
- **Frequencies:** All amounts (monthly, quarterly, etc.) are normalized to monthly via the `monthly_amount` property/calculation.
- **Post-Redirect-Get:** All POST handlers must redirect with status `303`.
- **Amount Parsing:** Use `parse_danish_amount` for existing budget inputs. Private ledgers use `src/goal_validation.py::money` instead: the legacy parser rounds excess precision, while ledgers must reject it and store integer øre.

## Private loans and savings

- `src/routes/goals.py`, `src/db/goals.py` and the `DataContext.goals()` / `goal()` methods own this independent feature. It never writes income, expenses or household data.
- Additive tables `goals` and `goal_entries` are created idempotently by `init_db`. Both store `user_id`; every read, update and delete is owner-scoped. Entry mutations also require the owned parent ID.
- Money is integer øre. Each input is capped at 1.000.000.000 kr.; positive amounts and targets are required, savings opening balance may be zero/omitted. Danish grouped/comma inputs and ungrouped dot decimals are accepted without float rounding.
- Loan progress is repaid / total borrowed, including additional borrowing. Savings progress is balance / target and can exceed 100%; only the visual bar is capped.
- All mutations replay history ordered by date, then entry ID for same-day entries. Opening balance is applied first on the start date. No step may go negative; corrections/deletions that invalidate later entries are rejected atomically. SQLite `BEGIN IMMEDIATE` serializes validation and writes.
- Metadata corrections preserve the kind; changing between loans/savings is intentionally unsupported. There are no interest calculations, schedules or automatic postings. Future dates are allowed for manually entered records and count immediately.
- Advanced demo examples live in `src/db/demo.py::get_demo_goals`. They are read-only, including direct POST requests; simple demo starts empty.
- Forms use native accessible dialogs and progressive fetch submission to retain invalid drafts and announce validation errors. No frontend build step.
- Local tests/previews can isolate both storage files via `BUDGET_DB_PATH` and `BUDGET_SESSIONS_PATH`. Never point these at production data. Unit and browser fixtures use temporary files.
- Regression seams: `tests/test_goals.py` (HTTP calculations, isolation, validation and consistency), `tests/test_session_path.py`, and `e2e/test_goals.py` (real browser interactions, mobile sizing, keyboard, demo and escaped text).
