# Golden list batched-read verification

Measured 2026-12-04 from the same local machine against the runtime PostgreSQL role,
using `SET TRANSACTION READ ONLY` and the actual list endpoint function. No cloud
writes or settings changes. Timings exclude connection/authentication/setup.

| Requested limit | Returned | Before statements | After statements | Before seconds | After seconds |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | 6 | 6 | 0.221 | 0.231 |
| 50 | 50 | 251 | 6 | 7.367 | 0.236 |
| 100 | 100 | 501 | 6 | 14.505 | 0.220 |
| 200 | 100 | 501 | 6 | 14.228 | 0.203 |

Before: commit `2d51d9f`. Implementation base: `30232bc` (intervening changes
were documentation only). All measured profiles used the source CRM fallback.
Statements include SAVEPOINT and RELEASE SAVEPOINT; authentication is excluded.
These are individual measurements, not a production latency guarantee.

The regression `test_list_100_profiles_has_bounded_roundtrips` failed before the
implementation with `100 profiles issued 501 statements` and passes afterward
with a six-statement ceiling. Related tests cover unchanged detail/list output,
RFM tie selection, core precedence, source registry/batch matching and ordering,
and session usability after a missing source table. Missing-table tests use local
SQLite; runtime PostgreSQL verification is read-only with the source table present.

Before this fix, deployed requests returned limit10 in 13.086 seconds and limit50
in 56.419 seconds; limit100 exceeded a 65-second client timeout. A concurrent
`/auth/me` returned HTTP500. Those observations establish the scaling problem,
not the exact exception behind every reported HTTP500. This change has not been
deployed; CI/review and authorized deployed verification remain required.
