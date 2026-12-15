# ReviewPilot AI

A Flask content-workflow app for managing companies, creating original content drafts from verified facts, and tracking internal review/approval.

## Deploy on Render
1. Create a GitHub repository and upload `app.py`, `requirements.txt`, `render.yaml`, and `.gitignore`.
2. Create a Render Web Service connected to the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Add environment variables:
   - `SECRET_KEY`: a long random secret
   - `ADMIN_USERNAME`: your chosen admin username
   - `ADMIN_PASSWORD`: a strong unique password
   - `DATABASE_PATH`: `/var/data/reviewpilot.db` only if you attach a persistent disk mounted at `/var/data`; otherwise leave unset for the default file path.
   - `OPENAI_API_KEY`: optional; required for AI draft generation
   - `OPENAI_MODEL`: optional; defaults to `gpt-4.1-mini`

## Important database note
On Render free web services, the local filesystem is ephemeral. Data can be lost on redeploy/restart. For reliable production storage, attach a persistent disk (where supported) or migrate to managed PostgreSQL before storing important data. The app initializes SQLite tables on Gunicorn import, fixing the missing `users` table error.

## Scope
This app generates original informational/marketing drafts from supplied verified company facts. It is not designed to fabricate customer reviews, testimonials, ratings, or personal experiences, or to bypass platform posting rules. Any external publishing integration must use the platform's authorized API and permissions.
