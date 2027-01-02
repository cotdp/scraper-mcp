# Cache TTL edge cases

Follow-up to PR #45, from its independent review.

## Acceptance criteria

- A zero TTL stores nothing, so it cannot evict live entries or be reused after a clock rollback.
- A TTL that cannot be represented as a float expiry is ignored like other invalid TTLs.
- All representable TTLs remain accepted; existing entries are not invalidated.

## Work

- [x] Reproduce both findings offline with failing regression tests.
- [x] Apply the guards and run the quality gates.
