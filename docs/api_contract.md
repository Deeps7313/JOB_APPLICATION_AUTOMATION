# API Contract

Status: blueprint. Phase 1 exposes `GET /health` and `GET /api/health` for real
and registers every route below as a `501 not_implemented` stub, so the surface
is fixed and auditable before handlers land. Handlers arrive in the phases noted
per group.

## 1. Binding conventions

These are not suggestions. Every handler added in later phases must satisfy them.

**C1 - Identity is server-side only.** The candidate id is derived from the
authenticated session. No request body, query parameter or header may carry a
candidate, user or owner id, and no schema defines such a field. A payload that
contains one is rejected by validation rather than ignored.

**C2 - Ownership is asserted per object.** Every endpoint that addresses an
object by id loads it and compares the row's owner against the session identity
inside the same transaction as the read or write. A mismatch returns `404`, not
`403`, so the API does not confirm that another candidate's id exists.

**C3 - Errors are sanitized.** The response envelope is always:

```json
{
  "error": {
    "code": "submission_guard_denied",
    "message": "Submission was not permitted.",
    "request_id": "b7c0f2a4-2a4e-4a0f-8b1a-9f0f1c3e5d77",
    "details": null
  }
}
```

`message` is a stable, non-sensitive description. `details` may list failed
guard check names but never hashes, tokens, paths or stack traces. Internal
exception text, file paths, SQL and dependency versions never appear in any
response body.

**C4 - CSRF.** Because authentication uses an HttpOnly cookie, every
state-changing method (`POST`, `PUT`, `PATCH`, `DELETE`) requires the
`X-CSRF-Token` header matching the session-bound token. `GET` handlers perform no
state change. `POST /api/auth/login` and `POST /api/auth/register` are exempt and
instead rate limited.

**C5 - Cookies.** `HttpOnly`, `Secure`, `SameSite=Lax` (strict for admin paths),
`Path=/`, rotating on privilege change. Session ids are opaque and stored
server-side; no JWT is readable by JavaScript, and nothing writes a token to
`localStorage`.

**C6 - Limits.** Default request body limit is `MAX_REQUEST_BYTES` (1 MiB);
resume upload uses `MAX_UPLOAD_BYTES` (5 MiB) and is the only endpoint that
accepts multipart data. Pagination is `limit` (default 20, max 100) plus a
cursor. Responses carry `X-Request-Id`.

**C7 - Rate limits.** Limits are per authenticated user (per IP when
unauthenticated) and are enforced server-side; `429` includes `Retry-After`.
The table below gives the Phase-1 baseline: "burst/min" is the short window and
"daily" the long window.

**C8 - Admin isolation.** `/api/admin/*` requires `role = 'admin'`. A candidate
session hitting an admin route gets `403` with code `forbidden_role` and an audit
row with `outcome = 'denied'`. Admin routes are never reachable through
`/api/applications/*` style candidate endpoints.

## 2. Health

| Method | Path | Auth | Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/health` | none | `{"status":"ok","service":"jobapply-api"}` | Liveness. No versions, paths, build info, dependency status. |
| GET | `/api/health` | none | same body | Same probe under the `/api` prefix, used by the reverse proxy and Compose healthcheck. |

Errors: none by design. If the process is not healthy it does not answer.

## 3. Authentication and profile (Phase 2)

| Method | Path | Auth | Request | Response | Errors | Rate limit |
| --- | --- | --- | --- | --- | --- | --- |
| POST | `/api/auth/register` | none | `RegisterRequest` (email, password) | `201 UserSummary` | 400 `validation_error`, 409 `email_taken`, 429 | 5/min per IP |
| POST | `/api/auth/login` | none | `LoginRequest` (email, password) | `200 UserSummary` + session cookie | 400, 401 `invalid_credentials`, 423 `account_locked`, 429 | 10/min per IP, progressive delay |
| POST | `/api/auth/logout` | session | empty | `204` | 401 | 30/min |
| GET | `/api/profile` | session | — | `ProfileResponse` | 401 | 120/min |
| PUT | `/api/profile` | session | `ProfileUpdateRequest` | `ProfileResponse` | 400, 401 | 60/min |
| GET | `/api/preferences` | session | — | `PreferencesResponse` | 401 | 120/min |
| PUT | `/api/preferences` | session | `PreferencesUpdateRequest` | `PreferencesResponse` | 400, 401 | 60/min |

Ownership: all four `/api/profile` and `/api/preferences` endpoints read and
write the row where `user_id = session user`. No owner id is accepted. Password
material never appears in a response body; `password_hash` is not in any schema.

## 4. Resumes (Phase 3)

| Method | Path | Auth | Request | Response | Errors | Rate limit |
| --- | --- | --- | --- | --- | --- | --- |
| POST | `/api/resumes/upload` | session | multipart `file` | `201 ResumeDetail` | 400 `validation_error`, 401, 413 `file_too_large`, 415 `unsupported_media_type`, 422 `malware_detected` or `file_signature_mismatch`, 429 | 10/day per user |
| GET | `/api/resumes` | session | — | `ResumeListResponse` | 401 | 120/min |
| GET | `/api/resumes/{id}` | session | — | `ResumeDetail` | 401, 404 | 120/min |
| POST | `/api/resumes/{id}/process` | session | empty | `202 ResumeProcessingStatus` | 401, 404, 409 `already_processing`, 422 `document_unreadable` | 20/day |
| GET | `/api/resumes/{id}/profile` | session | — | `ExtractedProfileResponse` | 401, 404, 409 `not_parsed` | 60/min |
| DELETE | `/api/resumes/{id}` | session | — | `204` | 401, 404 | 20/day |

Ownership: every `{id}` route filters by `candidate_id = session user AND
deleted_at IS NULL`. `DELETE` soft deletes the row, purges the candidate's
ChromaDB chunks for that resume version and returns `204`; requesting it again
returns `404`. File bytes are never served from a public URL: there is no
endpoint that returns a storage key, and downloads go through an
authorization-checked handler added in Phase 3.

## 5. Job discovery and matching (Phases 4-5)

| Method | Path | Auth | Request | Response | Errors | Rate limit |
| --- | --- | --- | --- | --- | --- | --- |
| POST | `/api/jobs/import` | session | `JobImportRequest` (url or pasted text) | `201 JobDetail` | 400, 401, 409 `duplicate_job`, 422 `source_not_permitted`, 429 | 30/day |
| POST | `/api/jobs/discover` | session | `DiscoverRequest` (optional role/location filters) | `202 DiscoverAccepted` | 401, 429, 503 `worker_unavailable` | 4/day |
| GET | `/api/jobs` | session | query: `status`, `limit`, `cursor` | `JobListResponse` | 400, 401 | 120/min |
| GET | `/api/jobs/{id}` | session | — | `JobDetail` | 401, 404 | 120/min |
| GET | `/api/matches` | session | query: `eligibility`, `min_score`, `limit`, `cursor` | `MatchListResponse` | 400, 401 | 120/min |
| GET | `/api/matches/{id}` | session | — | `MatchDetail` (eligibility, component scores, explanation) | 401, 404 | 120/min |

Ownership: `/api/jobs/*` exposes shared, non-personal job data but still
requires a session; `/api/matches*` is strictly candidate-scoped, filtering on
`job_matches.candidate_id = session user`. A match id belonging to another
candidate returns `404`. `POST /api/jobs/import` and `POST /api/jobs/discover`
only accept connectors on the permitted-source list; anything else is
`source_not_permitted`. Neither endpoint contacts a site without a permitted
interface, and neither bypasses a CAPTCHA, login or access control.

## 6. Applications (Phases 8-11)

| Method | Path | Auth | Request | Response | Errors | Rate limit |
| --- | --- | --- | --- | --- | --- | --- |
| POST | `/api/applications/prepare` | session | `PrepareApplicationRequest` (`job_id`) | `201 ApplicationDetail` | 400, 401, 404 `job_not_found`, 409 `not_eligible`, 409 `application_exists`, 429, 503 `llm_unavailable` | 20/day |
| GET | `/api/applications` | session | query: `status`, `limit`, `cursor` | `ApplicationListResponse` | 400, 401 | 120/min |
| GET | `/api/applications/{id}` | session | — | `ApplicationDetail` | 401, 404 | 120/min |
| PUT | `/api/applications/{id}` | session | `ApplicationUpdateRequest` (edited content) | `ApplicationDetail` with new `content_hash` | 400, 401, 404, 409 `not_editable`, 422 `validation_failed` | 60/min |
| POST | `/api/applications/{id}/approve` | session | `ApproveRequest` (`content_hash`) | `201 ApprovalRecord` | 400, 401, 404, 409 `content_hash_mismatch`, 409 `validation_failed`, 409 `missing_required_fields` | 30/min |
| POST | `/api/applications/{id}/reject` | session | `RejectRequest` (reason, optional) | `ApplicationDetail` | 400, 401, 404, 409 `not_rejectable` | 30/min |
| POST | `/api/applications/{id}/revoke-approval` | session | `RevokeApprovalRequest` (reason) | `ApplicationDetail` | 400, 401, 404, 409 `no_active_approval` | 30/min |
| POST | `/api/applications/{id}/submit` | session | `SubmitRequest` (`idempotency_key`) | `202 SubmissionAccepted` | 400, 401, 403 `submission_guard_denied`, 404, 409 `already_submitted`, 409 `duplicate_idempotency_key`, 423 `kill_switch_engaged`, 429 | 10/day |
| GET | `/api/applications/{id}/history` | session | — | `ApplicationHistoryResponse` (approvals, revocations, runs, audit trail) | 401, 404 | 60/min |

Ownership: every `{id}` route loads the application and requires
`applications.candidate_id = session user`; `application_documents`,
`application_answers` and `approval_records` are reachable only through that
application, never by their own ids. `PUT /api/applications/{id}` recomputes
`content_hash`, marks the active approval `superseded` and returns the
application to `awaiting_approval`; it never leaves an approval live over edited
content.

### 6.1 The submit rule

`POST /api/applications/{id}/submit` does not mean "the client says this is
approved, so submit it". The request body carries **only** an idempotency key.
The handler must:

1. Resolve the candidate from the session.
2. Load the application and assert ownership.
3. Load the `approval_records` row with `approval_status = 'active'`.
4. Recompute the content hash from the current stored content.
5. Build the `SubmissionGuardContext` and evaluate the guard in
   `app.security.automation_security.submission_guard`.
6. On denial, return `403 submission_guard_denied` with the failed check names
   and audit the denial. Nothing is queued.
7. On allow, insert `automation_runs` (`queued`, unique `idempotency_key`) and
   move the application to `submission_pending` in one transaction.

A client-supplied `approved: true` field, a cached frontend state, or a
previously validated hash is never sufficient. Reusing an idempotency key that
already exists returns `409 duplicate_idempotency_key` and starts nothing.

The boolean expression the guard evaluates is reproduced in
`security_design.md` section 6 and implemented in
`backend/app/security/automation_security/submission_guard.py`.

## 7. Workflow and administration (Phase 9 / Phase 12)

| Method | Path | Auth | Request | Response | Errors | Rate limit |
| --- | --- | --- | --- | --- | --- | --- |
| GET | `/api/workflows` | session | query: `status`, `limit`, `cursor` | `WorkflowListResponse` | 400, 401 | 60/min |
| GET | `/api/workflows/{id}` | session | — | `WorkflowDetail` (status, `current_node`, node history) | 401, 404 | 60/min |
| GET | `/api/scheduler/status` | session | — | `SchedulerStatusResponse` (last run per job type, next run, worker health) | 401, 503 | 30/min |
| POST | `/api/admin/workers/pause` | admin | `AdminActionRequest` (reason) | `AdminActionResponse` | 401, 403 `forbidden_role`, 429 | 10/min |
| POST | `/api/admin/workers/resume` | admin | `AdminActionRequest` | `AdminActionResponse` | 401, 403, 429 | 10/min |
| POST | `/api/admin/automation/disable` | admin | `AdminActionRequest` (scope, reason) | `AdminActionResponse` | 401, 403, 429 | 10/min |

Ownership: `/api/workflows*` filters on `workflow_runs.candidate_id = session
user`. The admin routes require the `admin` role, are rate limited, write an
`audit_logs` row with the acting admin, and take effect in the backend **and**
the worker process. A frontend toggle is not a kill switch: the flag is enforced
where the submission or automation would actually run.

## 8. Schema reference

Request and response models live in `backend/app/schemas/` and are the source of
truth for field-level validation. Phase 1 defines the shared error envelope and
the health response; the models named above are added by their owning phase.

Validation rules that are fixed now:

- Email: lowercased, trimmed, max 320 chars, format-checked.
- Password: 12-128 chars on registration, never echoed, never logged.
- Identifiers in paths: UUIDv4 format, rejected with `400` before any query.
- URLs: `http`/`https` only. `file://`, `javascript:`, `data:` and internal
  address literals are rejected, because imported URLs feed the automation
  allowlist later.
- Enum-valued filters: validated against the enum; an unknown value is a `400`,
  not a silent fallback.
- List endpoints: `limit` clamped to 100, cursor opaque, stable ordering.

## 9. Error code index

| Code | HTTP | Meaning |
| --- | --- | --- |
| `validation_error` | 400 | Request failed schema validation |
| `invalid_credentials` | 401 | Wrong email or password (never says which) |
| `authentication_required` | 401 | No valid session |
| `account_locked` | 423 | Too many failed attempts |
| `forbidden_role` | 403 | Authenticated but not permitted for this route |
| `submission_guard_denied` | 403 | Guard rejected the submission; body lists failed check names |
| `not_found` | 404 | Missing, deleted or not owned by the session user |
| `email_taken` | 409 | Registration conflict |
| `duplicate_job` | 409 | `dedupe_key` already stored |
| `application_exists` | 409 | Unique `(candidate_id, job_id)` already present |
| `already_submitted` | 409 | Application already in `submitted` |
| `content_hash_mismatch` | 409 | Approved content changed after approval |
| `duplicate_idempotency_key` | 409 | This submission attempt already exists |
| `no_active_approval` | 409 | Nothing to revoke |
| `file_too_large` | 413 | Upload exceeds the configured limit |
| `unsupported_media_type` | 415 | Extension, MIME type or file signature rejected |
| `malware_detected` | 422 | Scanner flagged the upload |
| `kill_switch_engaged` | 423 | Automation or submissions are administratively disabled |
| `rate_limit_exceeded` | 429 | Includes `Retry-After` |
| `not_implemented` | 501 | Phase-1 stub for a route whose phase has not started |
| `internal_error` | 500 | Generic. No internal detail. |
