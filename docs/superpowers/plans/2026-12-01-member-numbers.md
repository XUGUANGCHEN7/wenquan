# Unified member numbers

Approved: retain internal member IDs; add immutable eight-digit public numbers starting at 10000001, shared across both mini programs. Show and copy in member centers; search in the Web ledger. Keep all balances and order associations.

1. Add backend identity tests for unique sequential numbers, concurrent creation, stable numbers after login, existing-member backfill, and finance-only lookup by public number. Run failing tests first.
2. Add a database sequence and member number column with range/unique constraints. Allocate numbers transactionally for every ORM member insert; migration backfills by created_at/id and initializes the sequence beyond existing numbers. Never reset the sequence on account deletion.
3. Extend identity profiles and Web ledger lookup with member_no. Retain internal member_id API compatibility. Add a separate Web member-number search mode.
4. Configure ticket/dining WeChat clients independently. After verified WeChat phone authorization and explicit link_existing consent, permit a new app identity to link to an existing active, phone-verified member, only when that member has no identity in the target app. Never merge two existing members or overwrite the existing nickname or wallet. Audit links; keep same-app identity conflicts blocked.
5. Add dining mini-program login/phone-consent page and production navigation; keep development preview explicit. Show/copy server member_no in both member centers and explain account linking in both consent pages.
6. Run focused/full backend tests, both mini-program tests/builds and Web tests/build. Back up the local database, stop the local backend, apply the migration, restart the current checkout's backend and verify actual profiles and Web lookup. Do not perform real WeChat logins or payments; report missing merchant configuration accurately.
