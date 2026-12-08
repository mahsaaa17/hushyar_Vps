# Stage 1 controlled test plan

## Preconditions

- Use a disposable local PostgreSQL database or a mocked database.
- Apply migrations through `015_stage1_independent_audit.sql` in sequence.
- Do not point tests at the production database.
- Use mocked AI responses only.
- Create each interview version as a draft and leave it unapproved.
- Preserve and compare source IDs, source passages, concepts, codes, and evidence links.

## Interview 1 smoke test

1. Import Interview 1 into the disposable test database.
2. Create one Stage 1 version for `interview:<Interview 1 UUID>`.
3. Create a test job with small batches.
4. Run with mocked AI responses for success, missing IDs, duplicate IDs, malformed JSON, unexpected IDs, and truncated output.
5. Verify that no original concept or evidence text is changed.
6. Verify that researcher decisions remain separate and require explicit approval.
7. Verify every existing concept has one review row, with its original category
   associations and source passage links unchanged.
8. Record a formulation decision and a paradigm decision independently; confirm
   each has its own final value, reviewer, timestamp, and audit event.
9. Verify Stage 1 approval is blocked for missing AI assessments, insufficient
   evidence, or either unresolved researcher decision.
10. Verify Stage 2 receives only final approved formulations/categories from the
    approved per-interview Stage 1 version, together with original IDs/evidence.

## Interviews 2–13

Repeat the Interview 1 sequence for each interview, using the real source IDs only.
For each interview record:

- interview UUID and source-key
- concept count
- batch count
- completed batches
- missing/duplicate/unexpected AI cases
- retry and recovery result
- approved/rejected/requires-discussion count
- source/evidence trace check

Do not run real provider requests and do not run these checks against production until explicit approval is recorded.
