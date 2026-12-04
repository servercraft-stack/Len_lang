# Language platform: starter (steps 1-4)

## Run it
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py import_lexemes data/yoruba_starter.csv --language yor --name Yoruba --tonal   # imports as DRAFT
python manage.py runserver
```
1. Open http://127.0.0.1:8000/admin/ -> Lexicon -> Lexemes. Filter by language/status, search "ore",
   tick rows -> action "Mark selected as published" (after a native speaker has reviewed them).
   (Or import with `--publish` while developing.)
2. Try the API:
   - GET /api/v1/lexemes/?language=yor&search=ore
   - GET /api/v1/lexemes/?language=yor&search=water     (searches translations too)
3. Run the tests: `python manage.py test`

## Learning endpoints (need login; use session auth in the browsable API, or add token/JWT auth)
- GET  /api/v1/reviews/new/?language=yor&limit=10   words not started yet
- POST /api/v1/reviews/  {"lexeme": 12, "quality": 4}   submit a review (0-5)
- GET  /api/v1/reviews/due/?language=yor             words due today

## Switching to Postgres (recommended before real data)
pip install "psycopg[binary]" and replace DATABASES in config/settings.py. Later add the
pg_trgm / unaccent extensions for fuzzy search; the current `text_plain` search works without them.

## Content warning
data/yoruba_starter.csv is a small sample for testing. Have a native speaker verify every
entry (tone marks especially) before publishing to learners.

## Layout
apps/accounts   custom User (set before first migrate)
apps/languages  Language
apps/lexicon    Lexeme, Translation, AudioRecording, admin, CSV importer, read API
apps/courses    Course > Unit > Lesson > Exercise (admin only for now)
apps/learning   SM-2 scheduler (services/srs.py, pure Python), progress, review API
