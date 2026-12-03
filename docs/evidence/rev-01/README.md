# REV-01 fixture evidence

Collected on 3 December 2026 in an isolated loopback PostgreSQL 16 cluster, separate fixture/test databases, Django on port 8011 and Vite on port 5181. No live vendor credentials or data were used. Celery ran eagerly for the browser checks. This does not prove a real broker/worker deployment or production readiness.

## Commands

Run backend commands from `backend` with `DJANGO_ENV=test`, `POSTGRES_HOST=127.0.0.1`, `POSTGRES_PORT=56487`, `POSTGRES_DB=review_fixes`, and a separate `POSTGRES_TEST_DB` for each concurrent test run. The `.venv/Scripts/` executables were used on Windows.

```text
ruff check .
ruff format --check .
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py spectacular --file openapi.yaml --validate --fail-on-warn
python -m pytest -q --basetemp=var/review-fixes/pytest-full-final --tb=line
python -m pytest -q tests/test_idor_sweep.py tests/test_review_move_safety.py --basetemp=var/review-fixes/pytest-final-focused --tb=short
python -m pytest -q tests/test_device_details.py tests/test_review_move_safety.py --basetemp=var/review-fixes/pytest-release-patch --tb=short
```

Run frontend commands from `frontend`:

```text
npm run typecheck
npm run lint
npm run build
npx vitest run
npx playwright test --output=../backend/var/review-fixes/browser-release-traces
npx playwright test z-accessibility --output=../backend/var/review-fixes/axe-pass-traces
```

Browser environment: `E2E_BASE_URL=http://127.0.0.1:5181`; supply the synthetic demo password through `DEMO_USER_PASSWORD`. Seed a dedicated migrated database using that same environment value and `CELERY_TASK_ALWAYS_EAGER=true`. The QA API used `POSTGRES_DB=review_fixes_release`, `REQUIRE_SECOND_APPROVER=true`, and `LOGIN_THROTTLE_RATE=1000/min`. These are test settings, not deployment recommendations.

The migration proof used another fixture database (`review_rollback_01`) and a noninteractive Django shell script. It asserted fixture-only integrations, no batch history, then checked the existing record counts and proposal fields before and after reversing 0022 and reapplying it. [Actual preservation result](rollback-final.txt).

## Records

| Gate | Actual result |
| --- | --- |
| Full backend suite | 930 passed in 806.46 seconds |
| Permission and move safety | 16 passed in 54.27 seconds |
| Final notification/move safety and batch rate-limit regression | 34 passed in 50.94 seconds |
| Frontend unit suite | 187 passed, 48 files |
| Ruff | Checks pass; 295 files already formatted |
| Django / migration drift / OpenAPI | No issues / no changes / validation passed with warnings treated as failures |
| Frontend type check / lint / build | All pass; build 4.34 seconds, initial JS 397.30 kB (122.86 kB gzip) |
| Full browser run | 52 passed; two accessibility failures corrected afterward |
| Final all-page accessibility | Two passed, desktop and phone, 1.5 minutes |
| Migration round trip | Existing fixture records and proposal field preserved |

The final targeted backend run added a test after the 930-case full run, without changing production logic. The final frontend presentation changes received type/lint/build and all-page browser checks after the 187-case unit run.

- Backend suite, permission/move-safety rerun, final fixture patch checks and schema/migration checks: corresponding `backend-*.txt` files.
- Frontend type/lint/build and unit summary: `frontend-gates-final.txt` and `frontend-release.txt`. Full unit output includes jsdom's existing unimplemented anchor-navigation diagnostic; tests pass. No tests were skipped or disabled for it.
- Browser results: `browser-release.txt` records 52 passing functional scenarios and two then-failing accessibility scenarios. `axe-final.txt` records the all-page diagnosis; `axe-pass.txt` records the final two passing accessibility scenarios after corrections. Automated axe checks cover 22 pages at desktop/phone widths plus login; manual screen-reader review remains outstanding.
- [Desktop job history](jobs-1440.png) and [phone job history](jobs-390.png). The phone capture waits for the navigation margin transition to finish; tables scroll within their container.
- [Corrected failures](corrected-failures.txt) retains failed run summaries. An initial interactive migration harness also failed; only the corrected noninteractive preservation result is accepted evidence. A first fresh-browser seed omitted eager tasks and failed to connect to the absent local Redis broker; rerunning the idempotent seed with the documented eager setting succeeded.
- `changed-files.sha256` records paths and working-file hashes changed from baseline `6fc2758`, excluding this evidence directory. Git records the actual committed changes.

Raw API/server logs, traces and synthetic login values are intentionally not published. Retained text logs normalize encoding and whitespace; they do not represent CI execution. No CI or live API validation is claimed.
