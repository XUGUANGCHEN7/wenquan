# Resource Lifecycle Implementation Plan

**Goal:** Apply the user's requested removal of the retired housekeeping workflow across source, APIs, documentation and local databases.

**Architecture:** Inventory uses only booked/actual usage intervals. Finishing a stay completes it immediately. Returned lockers wait for a definite card recovery result, then release; unknown results keep the reservation.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, SQLite/MySQL, Vue, uni-app.

## Constraints and review focus

- Preserve unrelated working edits, payments, balances, orders, maintenance and reservations.
- Preserve the existing revision chain for deployed databases; add a forward migration that drops obsolete storage and removes obsolete audit content.
- Verify adjacent intervals, true overlaps, extension holds, repeated finish and repeated device callbacks.
- Keep historical identifier references only in migrations and migration regression fixtures where needed to upgrade old databases.
- Sanitize all local SQLite snapshots in the repository after making recovery copies in the system temporary directory.

## Tasks

- [x] Add failing tests for adjacent intervals, API/schema removal and locker release safety.
- [x] Remove obsolete models, timing, endpoints and client types/copy; update existing tests to current behavior.
- [x] Add an idempotent forward migration; test legacy upgrade, fresh upgrade, record preservation and integrity.
- [x] Update documents and regenerate OpenAPI; build all clients and run backend/client suites.
- [x] Apply and verify migration on local database files and inspect the final diff.

## Verification and decisions

- New lifecycle checks were observed failing before the production change, then passing.
- Legacy upgrade, repeated upgrade and fresh database schema checks passed; destructive downgrade explicitly requires a recovery copy.
- Historical migration tests target their historical revisions so they continue testing their original upgrades and downgrades without crossing the new irreversible data removal.
- Independent review identified a UTC/venue-clock mix in unfinished-stay protection. A failing regression reproduced it; the fix retains the original six-hour conservative guard using only usage interval values.
- All 10 local SQLite files were sanitized and passed integrity, foreign-key and full-text schema/data scans. Protected member, order, payment, wallet and dining rows were hashed before and after and matched.
- Recovery copies are outside the repository: C:/Users/16861/AppData/Local/Temp/wenquan-before-resource-update-2as3uryj.
- Web tests: 27 passed. Member client tests: 50 passed. Dining client tests: 29 passed. All three production builds passed. Dining generated AppID: wx0000000000000002.
- Final backend suite: 143 passed, 2 MySQL tests skipped; existing FastAPI/httpx deprecation warning. MySQL integration remains unverified without an isolated test database.
- Final source/generated-package scan contains no retired feature terminology outside historical migrations and regression tests; git diff --check passed.
