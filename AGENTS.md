# AGENTS.md

Rules for any agent working in this repository.

- Work on a branch and open a PR; never merge your own PR, never push to `main`.
- Run the full test suite before claiming done: `.venv/bin/python -m pytest -q`.
- Tests must not reach the real network: every HTTP source function takes an
  injectable `fetch`, and `tests/conftest.py` blocks `urllib.request.urlopen`.
- Tests must not touch the real data home: `tests/conftest.py` points
  `JOB_SEARCH_HOME` at a temporary directory.
- No secrets, tokens, cookies or personal data in commits; personal notes only under
  `private/` (git-ignored).
- `profile.md` facts are the only source for scoring and generated documents — never
  invent experience, dates or skills in templates or tests.
- Python 3.11+; no YAML parser dependency (profile and config are Markdown/JSON).
- Keep code dependency-light: stdlib for logic, FastAPI/Pydantic only for the
  dashboard API.
- The dashboard bundle `dashboard/dist/index.js` is hand-written IIFE JavaScript with
  an inline check (`node --check`); no build step.
