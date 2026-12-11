# Email Template Service

A standalone prototype of an email template service for a simulated (fictional) client.
It stores email templates, validates them for safety, and renders them to a **local preview only**.
Nothing is ever sent to an email provider.

## Features

- Create, list, fetch, and delete templates
- Templates are checked for unsafe content (`<script>`, `<iframe>`, inline event handlers, `javascript:` URLs)
- Templates use sandboxed Jinja2 with `{{ variable }}` placeholders
- HTML output is auto-escaped, so preview values cannot inject markup
- Every variable a template uses is detected automatically and must be supplied at preview time
- Consistent JSON error envelope with stable error codes
- SQLite persistence
- Secrets and settings come from environment variables only

## Tech stack

Python 3.10+, FastAPI, Pydantic v2, Jinja2 (sandboxed), SQLite, pytest, Git.

## Setup

```bash
git clone <your-repo-url>
cd email-template-service
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # optional; defaults work without it
```

## Run the service

```bash
uvicorn "app.main:create_app" --factory --reload
```

Open the interactive docs at http://127.0.0.1:8000/docs

## Run the tests

```bash
python -m pytest -v
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `EMAIL_SERVICE_DB` | `emails.db` | SQLite file path |
| `EMAIL_SERVICE_MAX_TEMPLATE_BYTES` | `100000` | Maximum combined size of subject and bodies |

## API reference

All errors use this shape:

```json
{ "error": { "code": "TEMPLATE_EXISTS", "message": "...", "details": {} } }
```

| Method | Path | Success | Errors |
|---|---|---|---|
| GET | `/health` | 200 | — |
| POST | `/templates` | 201 | 409 `TEMPLATE_EXISTS`, 413 `TEMPLATE_TOO_LARGE`, 422 `VALIDATION_ERROR`, `UNSAFE_TEMPLATE`, `INVALID_TEMPLATE`, `INVALID_SUBJECT` |
| GET | `/templates` | 200 | — |
| GET | `/templates/{id}` | 200 | 404 `TEMPLATE_NOT_FOUND` |
| DELETE | `/templates/{id}` | 204 | 404 `TEMPLATE_NOT_FOUND` |
| POST | `/templates/{id}/preview` | 200 | 404 `TEMPLATE_NOT_FOUND`, 422 `MISSING_VARIABLES`, `VARIABLE_TOO_LONG`, `RENDER_FAILED` |

### Business rules

1. Template names are lowercase letters, digits, `-` and `_`, up to 64 characters, and unique.
2. A repeated create with the same name returns 409 and does not create a duplicate.
3. Subjects must be a single line, so they cannot inject email headers.
4. Templates may not contain active content (script, iframe, event handlers, `javascript:` URLs).
5. Preview requires every variable the template uses. Each value is at most 1000 characters.
6. Preview is deterministic: the same template and values always give the same output.

## Examples

Create a template:

```bash
curl -X POST http://127.0.0.1:8000/templates \
  -H "Content-Type: application/json" \
  -d '{
    "name": "welcome",
    "subject": "Welcome, {{ first_name }}!",
    "html_body": "<h1>Hi {{ first_name }}</h1><p>Your plan: {{ plan }}</p>",
    "text_body": "Hi {{ first_name }}, your plan is {{ plan }}."
  }'
```

Response (201):

```json
{
  "id": "3f1c...",
  "name": "welcome",
  "subject": "Welcome, {{ first_name }}!",
  "variables": ["first_name", "plan"],
  "created_at": "2026-12-11T12:00:00+00:00"
}
```

Preview it locally:

```bash
curl -X POST http://127.0.0.1:8000/templates/<id>/preview \
  -H "Content-Type: application/json" \
  -d '{"variables": {"first_name": "Asha", "plan": "Pro"}}'
```

Response (200):

```json
{
  "template_id": "3f1c...",
  "subject": "Welcome, Asha!",
  "html": "<h1>Hi Asha</h1><p>Your plan: Pro</p>",
  "text": "Hi Asha, your plan is Pro.",
  "note": "Local preview only. Nothing was sent."
}
```

Missing variable (422):

```json
{ "error": { "code": "MISSING_VARIABLES", "message": "Required variables are missing.", "details": { "missing": ["plan"] } } }
```

## Project layout

```
app/
  config.py      environment-based settings
  errors.py      shared error type
  schemas.py     request validation models
  renderer.py    safety checks and sandboxed rendering
  storage.py     SQLite persistence
  main.py        FastAPI routes and business rules
tests/
  test_api.py    success, invalid, boundary, and repeated-request tests
```

## Security notes

- No secrets are stored in the repository. `.env` and database files are git-ignored.
- Rendering never sends email and never makes outbound network calls.
- Templates run in Jinja2's sandbox, and HTML values are escaped.
