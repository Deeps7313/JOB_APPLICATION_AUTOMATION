# Security Test Matrix

Each row is a control, the phase that implements it, and the test that proves it.
A control with no test is not yet verified, and this file says so rather than
claiming coverage.

Run the suite with:

```
cd backend && python3 -m pytest
```

## Status in Phase 1

Phase 1 delivers structure, contracts and the safety boundary. 89 tests pass. The
rows marked *pending* name the phase that owns them; they are listed here so the
gap is explicit and the test is written with the feature, not after it.

| # | Area | Control under test | Owning phase | Status |
| --- | --- | --- | --- | --- |
| 1 | Submission | Every guard predicate denies on its own | 1 | `tests/unit/test_submission_guard.py` |
| 2 | Submission | All failed predicates reported at once | 1 | `tests/unit/test_submission_guard.py` |
| 3 | Submission | Approval bound to content hash; any edit denies | 1 | `tests/unit/test_submission_guard.py` |
| 4 | Submission | Non-digest hash values fail closed | 1 | `tests/unit/test_submission_guard.py` |
| 5 | Submission | Revoked approval cannot authorise a submission | 1 | `tests/unit/test_submission_guard.py` |
| 6 | Submission | Kill switch blocks an approved application | 1 | `tests/unit/test_submission_guard.py` |
| 7 | Submission | Denial message carries check names only | 1 | `tests/unit/test_submission_guard.py` |
| 8 | Submission | No override flag exists on the guard | 1 | `tests/unit/test_submission_guard.py` |
| 9 | Submission | One guard implementation, no second copy | 1 | `tests/unit/test_submission_guard.py` |
| 10 | Submission | `POST /submit` fails closed and ignores payload claims | 1 | `tests/security/test_http_boundaries.py` |
| 11 | Config | Wildcard or malformed CORS origin rejected at startup | 1 | `tests/unit/test_config_guards.py` |
| 12 | Config | Non-PostgreSQL DSN rejected | 1 | `tests/unit/test_config_guards.py` |
| 13 | Config | Production refuses placeholder or short secrets | 1 | `tests/unit/test_config_guards.py` |
| 14 | Config | Production refuses debug mode, insecure cookie, SameSite none | 1 | `tests/unit/test_config_guards.py` |
| 15 | Config | Automation disabled by default | 1 | `tests/unit/test_config_guards.py` |
| 16 | Config | Secrets absent from `repr` and `str` | 1 | `tests/unit/test_config_guards.py` |
| 17 | HTTP | Security headers on success and on error responses | 1 | `tests/integration/test_api_surface.py` |
| 18 | HTTP | Single error envelope, no stack trace or dependency names | 1 | `tests/integration/test_api_surface.py` |
| 19 | HTTP | Untrusted `X-Request-Id` replaced | 1 | `tests/integration/test_api_surface.py` |
| 20 | HTTP | Oversized body rejected with 413 | 1 | `tests/integration/test_api_surface.py` |
| 21 | HTTP | Malformed path identifier never reaches a handler | 1 | `tests/integration/test_api_surface.py` |
| 22 | HTTP | Submitted secrets never echoed in a response | 1 | `tests/security/test_http_boundaries.py` |
| 23 | CORS | Preflight grants allowlisted origins only | 1 | `tests/security/test_http_boundaries.py` |
| 24 | Surface | Registered routes equal the documented contract | 1 | `tests/integration/test_api_surface.py` |
| 25 | Surface | Unimplemented routes answer 501, not a fake success | 1 | `tests/integration/test_api_surface.py` |
| 26 | Schema | Metadata matches the Alembic baseline | 1 | `tests/integration/test_schema_parity.py` |
| 27 | Auth | Password hashing uses Argon2id; no plaintext column | 2 | pending |
| 28 | Auth | Brute-force lockout and progressive delay | 2 | pending |
| 29 | Auth | Session rotation, expiry and revocation | 2 | pending |
| 30 | Authz | Cross-candidate resume read, list and delete denied | 2 | pending |
| 31 | Authz | Cross-candidate application read and approve denied | 2 | pending |
| 32 | Authz | Client-supplied candidate id is never trusted | 2 | pending |
| 33 | CSRF | Cookie-authenticated state change requires a token | 2 | pending |
| 34 | Upload | Extension, MIME type, file signature and size validated | 3 | pending |
| 35 | Upload | Malformed or oversized document rejected before parsing | 3 | pending |
| 36 | Upload | Malware scan blocks a known-bad sample | 3 | pending |
| 37 | Storage | Resumes stored outside the web root under random keys | 3 | pending |
| 38 | Storage | Download requires an authenticated, owning session | 3 | pending |
| 39 | Discovery | Only permitted job sources are ingested | 4 | pending |
| 40 | Discovery | Duplicate jobs not created twice | 4 | pending |
| 41 | Eligibility | Ambiguous description yields `needs_review`, not a rejection | 5 | pending |
| 42 | RAG | Cross-candidate retrieval is rejected before any query | 6 | pending |
| 43 | RAG | Retrieval is filtered by candidate namespace and version | 6 | pending |
| 44 | AI | Prompt injection in a job description is treated as data | 7 | pending |
| 45 | AI | Unsupported claims are flagged, not silently persisted | 7 | pending |
| 46 | AI | Model call, token and time limits enforced | 7 | pending |
| 47 | AI | LLM has no tool that submits or approves | 7 | pending |
| 48 | Approval | Content change after approval invalidates the approval | 10 | pending |
| 49 | Approval | Approval revocation is recorded and effective | 10 | pending |
| 50 | Automation | Domain allowlist refuses other hosts | 11 | pending |
| 51 | Automation | Private and internal addresses are unreachable | 11 | pending |
| 52 | Automation | CAPTCHA, OTP or login wall stops the run | 11 | pending |
| 53 | Automation | Duplicate submission prevented by idempotency key | 11 | pending |
| 54 | Automation | Unknown outcome recorded as unknown, never retried | 11 | pending |
| 55 | Incident | Kill switch stops workers and blocks submissions | 12 | pending |
| 56 | Incident | Session revocation takes effect immediately | 12 | pending |
| 57 | Audit | Security events logged without resume content or secrets | 12 | pending |

## Notes

- Tests in `tests/security/` deliberately attempt the attack rather than assert a
  helper's return value. A control that cannot be attacked in a test is not
  proven.
- `tests/automation/` stays empty in Phase 1: there is no browser code to attack
  yet. Phase 11 fills it.
- The rows above are requirements, not a certification claim. Passing them is
  evidence of specific properties, not a statement that the system is secure in
  general.
