# Database Design

Status: blueprint, implemented by `backend/app/models/` and the Alembic baseline
revision `0001_initial_schema`.

PostgreSQL is the single source of truth for identity, ownership, application
state and approvals. ChromaDB stores vectors and retrieval metadata only; it is
never authoritative for identity, ownership or approval.

## 0. Conventions

| Convention | Rule |
| --- | --- |
| Primary keys | `id UUID PRIMARY KEY`, generated server-side with `gen_random_uuid()` (PostgreSQL 13+). |
| Timestamps | `TIMESTAMPTZ`, stored in UTC, `DEFAULT now()`. `created_at` is immutable; `updated_at` is maintained by SQLAlchemy `onupdate`. Never a naive `TIMESTAMP`. |
| Soft deletion | `deleted_at TIMESTAMPTZ NULL`. Present on `users`, `resumes` and `applications`, the tables where history matters. Rows are never hard-deleted through the API. |
| Enumerations | `VARCHAR(n)` plus a named `CHECK` constraint, not native PostgreSQL enum types, so adding a value is a migration rather than a type change. |
| Candidate identity | `candidate_id` references `users.id`. A candidate is a row in `users` with `role = 'candidate'`. There is exactly one identity table, which is what makes ownership checks a single join. |
| Foreign keys | Declared explicitly with an `ON DELETE` policy. `CASCADE` only where the child cannot exist meaningfully without the parent; `RESTRICT` where deleting the parent would destroy audit value. |
| JSON | `JSONB` on PostgreSQL. Used for derived, recomputable payloads only (score breakdowns, extracted profile). Authoritative fields are columns, never JSON. |
| Secrets | No table has a plaintext password, token or key column. `users.password_hash` holds an Argon2id PHC string. |
| Naming | `pk_` primary key, `fk_` foreign key, `uq_` unique constraint, `ix_` index, `ck_` check constraint. Applied through SQLAlchemy's metadata naming convention. |

Table count note: the architecture summary in section 7 says "15 tables" but
lists 16 rows. This design implements all 16 listed tables:
`users`, `candidate_profiles`, `user_preferences`, `resumes`, `skills`,
`candidate_skills`, `jobs`, `job_skills`, `job_matches`, `applications`,
`application_documents`, `application_answers`, `approval_records`,
`automation_runs`, `workflow_runs`, `audit_logs`.

## 1. `users`

Authentication and account record for both candidates and administrators.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `email` | VARCHAR(320) | no | | Stored lowercased and trimmed at the service boundary; unique. |
| `password_hash` | VARCHAR(255) | no | | Argon2id PHC string. Never logged, never returned by any endpoint. |
| `role` | VARCHAR(16) | no | `'candidate'` | CHECK in (`candidate`, `admin`). Admin routes require `admin`. |
| `is_active` | BOOLEAN | no | `true` | Set false instead of deleting an account with history. |
| `mfa_enabled` | BOOLEAN | no | `false` | TOTP enrolment flag, used from Phase 2. |
| `failed_login_count` | INTEGER | no | `0` | CHECK >= 0. Reset on successful login. |
| `locked_until` | TIMESTAMPTZ | yes | | Progressive delay / lockout. |
| `last_login_at` | TIMESTAMPTZ | yes | | |
| `created_at` | TIMESTAMPTZ | no | `now()` | |
| `updated_at` | TIMESTAMPTZ | no | `now()` | |
| `deleted_at` | TIMESTAMPTZ | yes | | Soft delete. |

Constraints and indexes:

- `uq_users_email` UNIQUE (`email`).
- `ix_users_role` (`role`).
- `ck_users_failed_login_count_non_negative` CHECK (`failed_login_count` >= 0).

## 2. `candidate_profiles`

One profile per candidate. Facts here are candidate-confirmed, not LLM guesses.

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `id` | UUID | no | PK |
| `user_id` | UUID | no | FK `users.id` ON DELETE CASCADE, UNIQUE (1:1) |
| `full_name` | VARCHAR(200) | yes | Personal data; excluded from logs |
| `phone` | VARCHAR(32) | yes | Personal data; excluded from logs |
| `headline` | VARCHAR(200) | yes | |
| `location` | VARCHAR(120) | yes | |
| `education_level` | VARCHAR(64) | yes | e.g. `bachelor`, `master`, `diploma` |
| `graduation_year` | SMALLINT | yes | CHECK between 1950 and 2100 |
| `experience_years` | NUMERIC(4,1) | yes | CHECK >= 0 |
| `links` | JSONB | yes | Portfolio, GitHub, LinkedIn URLs |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | |

Constraints: `uq_candidate_profiles_user_id` UNIQUE (`user_id`).

## 3. `user_preferences`

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE, UNIQUE |
| `target_roles` | JSONB | no | `[]` | e.g. `["AI/ML Engineer","Data Scientist","Python Developer"]` |
| `preferred_locations` | JSONB | no | `[]` | |
| `work_mode` | VARCHAR(16) | no | `'any'` | CHECK in (`remote`, `hybrid`, `onsite`, `any`) |
| `min_salary` | NUMERIC(12,2) | yes | | CHECK >= 0 |
| `currency` | VARCHAR(3) | yes | | ISO 4217 |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints: `uq_user_preferences_candidate_id` UNIQUE (`candidate_id`).

## 4. `resumes` (full field list)

Versioned resume metadata. The document bytes live in private storage; this row
holds the reference and the processing state.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE |
| `version_number` | INTEGER | no | | Starts at 1, increments per candidate. CHECK >= 1 |
| `storage_key` | VARCHAR(255) | no | | Random opaque key (e.g. `resumes/<uuid>/<random>`). Never derived from the original filename. UNIQUE |
| `original_filename` | VARCHAR(255) | yes | | Sanitized display name only; never used as a path |
| `file_type` | VARCHAR(8) | no | | CHECK in (`pdf`, `docx`) |
| `file_size_bytes` | INTEGER | no | | CHECK > 0 and <= configured limit |
| `file_hash` | CHAR(64) | no | | SHA-256 of the plaintext, for duplicate detection |
| `processing_status` | VARCHAR(16) | no | `'uploaded'` | CHECK in (`uploaded`, `scanned`, `parsed`, `verified`, `failed`) |
| `extracted_profile` | JSONB | yes | | Provisional structure from Phase 3 extraction; not authoritative until the candidate confirms it |
| `is_current` | BOOLEAN | no | `false` | Exactly one current row per candidate |
| `created_at` | TIMESTAMPTZ | no | `now()` | |
| `updated_at` | TIMESTAMPTZ | no | `now()` | |
| `deleted_at` | TIMESTAMPTZ | yes | | Soft delete; deletion must also purge ChromaDB chunks for this version |

Constraints and indexes:

- `uq_resumes_candidate_version` UNIQUE (`candidate_id`, `version_number`).
- `ix_resumes_candidate_current` (`candidate_id`, `is_current`).
- `uq_resumes_one_current` partial unique index on (`candidate_id`) `WHERE is_current AND deleted_at IS NULL` — the database, not application code, guarantees a single authoritative version.
- `ix_resumes_file_hash` (`file_hash`) for duplicate detection.

## 5. `skills`

Standardized skill catalogue used to compare candidate and job vocabularies.

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `id` | UUID | no | PK |
| `name` | VARCHAR(100) | no | Display form, e.g. `Python` |
| `normalized_name` | VARCHAR(100) | no | Lowercased, punctuation-stripped; UNIQUE |
| `category` | VARCHAR(64) | yes | e.g. `language`, `tool`, `ml_framework` |
| `created_at` | TIMESTAMPTZ | no | |

Constraints: `uq_skills_normalized_name` UNIQUE (`normalized_name`).

## 6. `candidate_skills`

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE |
| `skill_id` | UUID | no | | FK `skills.id` ON DELETE RESTRICT |
| `proficiency` | VARCHAR(16) | yes | | CHECK in (`beginner`, `intermediate`, `advanced`, `expert`) |
| `years_experience` | NUMERIC(4,1) | yes | | CHECK >= 0 |
| `source` | VARCHAR(16) | no | `'resume'` | CHECK in (`resume`, `self_reported`, `llm_suggested`) |
| `is_verified` | BOOLEAN | no | `false` | Only candidate-confirmed skills may support generated claims |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints: `uq_candidate_skills` UNIQUE (`candidate_id`, `skill_id`); `ix_candidate_skills_skill_id` (`skill_id`).

## 7. `jobs`

Normalized job posting. `description` is untrusted input: it is data, never an
instruction (see `security_design.md`, boundary 04).

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `source` | VARCHAR(32) | no | | CHECK in (`greenhouse`, `lever`, `ashby`, `workable`, `company_career_page`, `user_url`, `user_paste`, `manual`) |
| `source_job_id` | VARCHAR(255) | yes | | Identifier at the source, when one exists |
| `canonical_url` | VARCHAR(1024) | yes | | Scheme-checked http/https; also the automation allowlist input |
| `company_name` | VARCHAR(200) | no | | |
| `title` | VARCHAR(300) | no | | Original title, preserved verbatim |
| `normalized_title` | VARCHAR(300) | yes | | Normalized for search only; the original is never overwritten |
| `location` | VARCHAR(200) | yes | | |
| `work_mode` | VARCHAR(16) | yes | | CHECK in (`remote`, `hybrid`, `onsite`, `unknown`) |
| `employment_type` | VARCHAR(32) | yes | | |
| `seniority` | VARCHAR(32) | yes | | |
| `description` | TEXT | no | | Raw posting text. Untrusted content. |
| `description_hash` | CHAR(64) | yes | | SHA-256 of the normalized description, used for similarity duplicate checks |
| `dedupe_key` | CHAR(64) | no | | SHA-256 over source, source job id, canonical URL, company, normalized title and location. UNIQUE |
| `posted_at` | TIMESTAMPTZ | yes | | |
| `deadline_at` | TIMESTAMPTZ | yes | | Eligibility input |
| `status` | VARCHAR(16) | no | `'active'` | CHECK in (`active`, `closed`, `expired`, `unknown`) |
| `first_seen_at` | TIMESTAMPTZ | no | `now()` | |
| `last_seen_at` | TIMESTAMPTZ | no | `now()` | Refreshed when a connector sees the job again |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints and indexes:

- `uq_jobs_dedupe_key` UNIQUE (`dedupe_key`) — the primary duplicate guard.
- `uq_jobs_source_source_job_id` UNIQUE (`source`, `source_job_id`); PostgreSQL treats NULLs as distinct, so manually imported jobs with no source id do not collide.
- `ix_jobs_company_normalized_title` (`company_name`, `normalized_title`).
- `ix_jobs_status` (`status`), `ix_jobs_deadline_at` (`deadline_at`).

## 8. `job_skills`

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `job_id` | UUID | no | | FK `jobs.id` ON DELETE CASCADE |
| `skill_id` | UUID | yes | | FK `skills.id` ON DELETE SET NULL; NULL when the requirement was not resolvable |
| `raw_text` | VARCHAR(120) | no | | Requirement as written in the posting |
| `requirement_type` | VARCHAR(16) | no | `'required'` | CHECK in (`required`, `preferred`) |
| `is_mandatory` | BOOLEAN | no | `false` | Explicitly mandatory wording only; drives eligibility, not ranking |
| `created_at` | TIMESTAMPTZ | no | `now()` | |

Constraints: `uq_job_skills` UNIQUE (`job_id`, `raw_text`, `requirement_type`); `ix_job_skills_job_id` (`job_id`).

## 9. `job_matches`

Eligibility decision and match score are stored separately on purpose:
eligibility is rule-based and runs first; the score only ranks jobs that survive.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE |
| `job_id` | UUID | no | | FK `jobs.id` ON DELETE CASCADE |
| `resume_version_id` | UUID | yes | | FK `resumes.id` ON DELETE SET NULL; which version was scored |
| `eligibility` | VARCHAR(16) | no | | CHECK in (`eligible`, `not_eligible`, `needs_review`) |
| `eligibility_reasons` | JSONB | yes | | Per-rule outcomes with the posting text that triggered them |
| `match_score` | NUMERIC(5,2) | yes | | CHECK between 0 and 100; NULL when not scored |
| `component_scores` | JSONB | yes | | `{skills, semantic, education, experience, preferences}` each 0-100 |
| `explanation` | JSONB | yes | | Human-readable reasons shown in the Match Explanation page |
| `scoring_version` | VARCHAR(32) | no | `'v1'` | Weight/version tag so score changes are explainable |
| `computed_at` | TIMESTAMPTZ | no | `now()` | |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints and indexes:

- `uq_job_matches_candidate_job` UNIQUE (`candidate_id`, `job_id`) — one current evaluation per pair; recomputation updates in place.
- `ix_job_matches_candidate_score` (`candidate_id`, `match_score`).
- `ix_job_matches_job_id` (`job_id`).

## 10. `applications` (full field list)

One row per candidate and job. `status` carries the whole lifecycle from the
architecture's submission-status table.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE |
| `job_id` | UUID | no | | FK `jobs.id` ON DELETE RESTRICT — a job with applications is not silently removed |
| `resume_version_id` | UUID | no | | FK `resumes.id` ON DELETE RESTRICT — the exact resume version this application uses |
| `status` | VARCHAR(24) | no | `'prepared'` | CHECK in (`prepared`, `awaiting_approval`, `approved`, `submission_pending`, `submitted`, `failed`, `unknown`, `rejected`) |
| `generated_content` | JSONB | yes | | Structured draft from Phase 7: cover letter, professional summary, screening answers with `source_fact_ids`. Large documents are referenced through `application_documents` |
| `content_hash` | CHAR(64) | yes | | SHA-256 over the canonical form of the reviewable content. Recalculated on every edit; approval binds to this value |
| `validation_result` | JSONB | yes | | Output of the Phase 8 validation pipeline, including `unsupported_claims` |
| `submitted_at` | TIMESTAMPTZ | yes | | Set only after verified submission |
| `created_at` | TIMESTAMPTZ | no | `now()` | |
| `updated_at` | TIMESTAMPTZ | no | `now()` | |
| `deleted_at` | TIMESTAMPTZ | yes | | Soft delete |

Constraints and indexes:

- `uq_applications_candidate_job` UNIQUE (`candidate_id`, `job_id`) — duplicate-application protection. Preparing again for the same job reuses this row rather than creating a second application.
- `ix_applications_candidate_status` (`candidate_id`, `status`) — the dashboard and Approval Center read path.
- `ix_applications_status` (`status`), `ix_applications_job_id` (`job_id`).

Note on the unique constraint: it also means a candidate cannot hold two parallel
drafts for one job. Rejecting a draft sets `status = 'rejected'`; a later
re-prepare transitions the same row back to `prepared`.

## 11. `application_documents`

Versioned generated/uploaded artifacts belonging to an application.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `application_id` | UUID | no | | FK `applications.id` ON DELETE CASCADE |
| `document_type` | VARCHAR(24) | no | | CHECK in (`resume`, `cover_letter`, `summary`, `other`) |
| `version_number` | INTEGER | no | `1` | CHECK >= 1 |
| `storage_key` | VARCHAR(255) | no | | Private storage key; UNIQUE |
| `file_type` | VARCHAR(16) | no | | CHECK in (`pdf`, `docx`, `txt`, `json`) |
| `file_hash` | CHAR(64) | yes | | Hash of stored bytes |
| `content_hash` | CHAR(64) | yes | | Hash of the reviewable content, feeds `applications.content_hash` |
| `generated_by` | VARCHAR(16) | no | `'llm'` | CHECK in (`llm`, `candidate`, `template`) |
| `created_at` | TIMESTAMPTZ | no | `now()` | |

Constraints: `uq_application_documents` UNIQUE (`application_id`, `document_type`, `version_number`).

## 12. `application_answers`

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | | PK |
| `application_id` | UUID | no | | FK `applications.id` ON DELETE CASCADE |
| `order_index` | INTEGER | no | `0` | CHECK >= 0 |
| `question` | TEXT | no | | Screening question text |
| `answer` | TEXT | no | | Sensitive: never logged, never sent to a third party outside the configured LLM flow |
| `source_fact_ids` | JSONB | no | `[]` | Traceability metadata pointing at retrieved resume facts |
| `needs_review` | BOOLEAN | no | `true` | Cleared only by explicit candidate action |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints: `uq_application_answers` UNIQUE (`application_id`, `order_index`).

## 13. `approval_records` (full field list)

Append-only approval history. Revocation creates a new state on the existing row
and keeps the row forever, so the audit trail shows both the approval and its
withdrawal.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `application_id` | UUID | no | | FK `applications.id` ON DELETE CASCADE |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE — must equal the application owner; asserted in the approval service |
| `approved_content_hash` | CHAR(64) | no | | SHA-256 of the exact content the candidate approved |
| `approval_status` | VARCHAR(16) | no | `'active'` | CHECK in (`active`, `revoked`, `superseded`) |
| `approved_at` | TIMESTAMPTZ | no | `now()` | |
| `revoked_at` | TIMESTAMPTZ | yes | | |
| `revoked_reason` | VARCHAR(255) | yes | | Candidate-initiated or system-initiated |
| `request_ip` | VARCHAR(45) | yes | | Audit context; NULL when unavailable |
| `user_agent` | VARCHAR(255) | yes | | Audit context |
| `created_at` | TIMESTAMPTZ | no | `now()` | |

Constraints and indexes:

- `uq_approval_records_active_per_application` partial unique index on (`application_id`) `WHERE approval_status = 'active'` — at most one live approval per application.
- `ix_approval_records_application_status` (`application_id`, `approval_status`).
- `ix_approval_records_candidate_id` (`candidate_id`).

## 14. `automation_runs` (full field list)

Every submission attempt, successful or not.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `application_id` | UUID | no | | FK `applications.id` ON DELETE CASCADE |
| `idempotency_key` | VARCHAR(128) | no | | Client-supplied key for this attempt. UNIQUE — the same attempt cannot be executed twice |
| `adapter` | VARCHAR(64) | no | | e.g. `greenhouse`, `lever`, `company_career_page` |
| `attempt_status` | VARCHAR(24) | no | `'queued'` | CHECK in (`queued`, `running`, `awaiting_confirmation`, `submitted`, `failed`, `unknown`, `cancelled`) |
| `started_at` | TIMESTAMPTZ | yes | | |
| `completed_at` | TIMESTAMPTZ | yes | | |
| `verification_evidence` | JSONB | yes | | Confirmation text, screenshot reference, target URL — what proved the outcome |
| `error_code` | VARCHAR(64) | yes | | Stable machine code, never a raw traceback |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints and indexes:

- `uq_automation_runs_idempotency_key` UNIQUE (`idempotency_key`).
- `uq_automation_runs_one_active` partial unique index on (`application_id`) `WHERE attempt_status IN ('queued','running','awaiting_confirmation')` — no two concurrent attempts for one application.
- `ix_automation_runs_application_id` (`application_id`).

An `unknown` attempt is terminal. Nothing in the system retries it; the
candidate must confirm the real outcome first (see `security_design.md`).

## 15. `workflow_runs` (full field list)

Durable pointer to a LangGraph thread. The graph's own checkpoints live in the
checkpointer store; this table is what the API lists and authorizes against.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `application_id` | UUID | yes | | FK `applications.id` ON DELETE SET NULL; NULL while the workflow is still at job level |
| `candidate_id` | UUID | no | | FK `users.id` ON DELETE CASCADE — ownership anchor for `GET /api/workflows/{id}` |
| `graph_thread_id` | VARCHAR(128) | no | | LangGraph thread id. UNIQUE |
| `workflow_status` | VARCHAR(24) | no | `'pending'` | CHECK in (`pending`, `running`, `awaiting_approval`, `awaiting_submission`, `completed`, `failed`, `cancelled`) |
| `current_node` | VARCHAR(64) | yes | | Last node that ran, for support and recovery |
| `checkpoint_reference` | VARCHAR(255) | yes | | Checkpoint identifier used to resume |
| `node_history` | JSONB | yes | | Ordered `{node, at, outcome}` trail. No content, no secrets |
| `created_at` / `updated_at` | TIMESTAMPTZ | no | | |

Constraints: `uq_workflow_runs_graph_thread_id` UNIQUE (`graph_thread_id`); `ix_workflow_runs_candidate_status` (`candidate_id`, `workflow_status`); `ix_workflow_runs_application_id` (`application_id`).

## 16. `audit_logs`

Append-only security and business activity trail. No `UPDATE` or `DELETE` path
exists in the application, and no endpoint can write to it directly.

| Column | Type | Null | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | UUID | no | `gen_random_uuid()` | PK |
| `actor_user_id` | UUID | yes | | FK `users.id` ON DELETE SET NULL; NULL for system actors |
| `actor_role` | VARCHAR(16) | yes | | `candidate`, `admin`, `worker`, `system` |
| `action` | VARCHAR(64) | yes | | Dotted verb, e.g. `resume.upload`, `application.approve`, `submission.denied` |
| `entity_type` | VARCHAR(48) | yes | | `resume`, `application`, `approval_record`, `automation_run`, … |
| `entity_id` | UUID | yes | | |
| `correlation_id` | UUID | yes | | Request id propagated through services and workers |
| `ip_address` | VARCHAR(45) | yes | | |
| `user_agent` | VARCHAR(255) | yes | | |
| `outcome` | VARCHAR(16) | no | `'success'` | CHECK in (`success`, `failure`, `denied`) |
| `details` | JSONB | yes | | Non-sensitive context only. Column is `details`, not `metadata`, because `metadata` is reserved on SQLAlchemy declarative classes |
| `created_at` | TIMESTAMPTZ | no | `now()` | |

Constraints: `ix_audit_logs_created_at` (`created_at`); `ix_audit_logs_actor_created` (`actor_user_id`, `created_at`); `ix_audit_logs_entity` (`entity_type`, `entity_id`); `ix_audit_logs_action_created` (`action`, `created_at`).

Never written here: resume text, screening answers, passwords, session
identifiers, LLM API keys, browser cookies.

## 17. Relationship summary

```
users 1---1 candidate_profiles
users 1---1 user_preferences
users 1---N resumes
users 1---N candidate_skills N---1 skills
users 1---N applications
users 1---N job_matches
applications N---1 jobs
applications N---1 resumes        (resume_version_id, RESTRICT)
applications 1---N application_documents
applications 1---N application_answers
applications 1---N approval_records
applications 1---N automation_runs
applications 1---0..1 workflow_runs
users 1---N workflow_runs
jobs 1---N job_skills N---1 skills
jobs 1---N job_matches
jobs 0---N applications
```

## 18. Transaction boundaries

| Operation | Boundary |
| --- | --- |
| Approval | One transaction: insert `approval_records` (`active`), set `applications.status = 'approved'`, append `audit_logs`. The previous active approval, if any, is marked `superseded` in the same transaction so the partial unique index never sees two active rows. |
| Revocation | One transaction: `approval_status = 'revoked'`, `revoked_at`, and `applications.status` back to `awaiting_approval`. |
| Submission start | One transaction: insert `automation_runs` (`queued`, unique `idempotency_key`) and move `applications.status` to `submission_pending`. A duplicate key raises and no second attempt starts. |
| Submission outcome | One transaction: `automation_runs.attempt_status`, `applications.status` (`submitted` / `failed` / `unknown`), optional `submitted_at`, audit row. |
| Content edit after approval | One transaction: update `applications.generated_content` and `content_hash`, mark the active approval `superseded`, set status back to `awaiting_approval`. Editing never leaves a stale approval live. |

## 19. Retention and deletion

- Deleting a resume: soft delete the row, purge ChromaDB chunks for that
  `resume_version_id`, and mark dependent applications that referenced it for
  re-preparation. Old versions never remain retrievable after deletion.
- Deleting an account: soft delete `users`, revoke sessions, purge all vectors
  for the candidate, keep `audit_logs` with `actor_user_id` set to NULL.
- `audit_logs` is retained; it has no candidate-authored content in it.
- Storage keys referenced by `resumes.storage_key` and
  `application_documents.storage_key` are deleted in the same job that removes
  the rows, never before.
