# Tracing and PHI Redaction

| | |
|---|---|
| Author | Devansh (built by SWE-A, Gate 1) |
| Status | Draft |
| Last updated | 2026-12-15 |
| Code | `remitwatch/redact.py`, `llm/guard.py`, `tracing.py`, `phi_scan.py`, `phi_eval.py`, `evals/cases/phi_leak.json` |

## Problem

Non-negotiable 5: PHI is redacted before logging, tracing or sending to any third party. The pipeline now has four ways out of the process: model prompts, trace spans, log records and saved files (proposals, `evals/latest.md`). Each needs redaction that cannot be skipped, and a check that proves no identifier got through.

## Decision

- **One redactor, three entry points.** `redact_text` (regex, line by line), `redact_obj` (values under PHI keys are replaced by key, other strings by `redact_text`) and `redact_request` (system, text, tool-use and tool-result blocks). Placeholders are `[NAME]`, `[DOB]`, `[MEMBER_ID]`, `[ADDRESS]`, `[PHONE]`. Line count is kept and placeholders are never re-matched, so it is idempotent and line labels still line up.
- **Minimum necessary.** Claim id, ICN, CPT, CARC/RARC, money, NPI, dates of service, provider names and the D11 business addresses and phones stay, because the matcher and explainer need them. DOB is only caught next to a label (`DOB`, `Date of Birth`, `Birth Date`) or a PHI key, so a date of service is never redacted.
- **Fail-closed everywhere.** Any error inside redaction raises `RedactionError`. The guard then refuses to send (`LLMError`, inner client never called), the exporter drops the span, and the log filter drops the message text.
- **The guard is the only outbound path.** `RedactingClient` redacts, records the redacted request in `PromptLog` and opens span `llm.{purpose}` with ids, model and token counts only. Thinking blocks go back to the provider byte-for-byte: they are its own signed output, made from already-redacted input, and any edit breaks the signature. On trace and log paths their text is redacted like any other text, and `phi_scan` skips only the opaque blobs of these blocks: a thinking `signature`, and a `redacted_thinking` block's `data`, each skipped only when its own `type` matches and the value has no spaces. A redacted_thinking block with opaque `data` also passes the guard unchanged. Unsigned or non-opaque blocks are redacted.
- **Tracing redacts twice.** `SpanHandle.set` takes scalars only and redacts strings on the way in. The custom JSONL exporter redacts them again on the way out. It is the only code that writes trace files. The module keeps its own `TracerProvider`, never the global one, and turns off the SDK's own exception recording, which would store the raw message. `fail()` stores a redacted type and message instead.
- **Logs.** `install_log_redaction` adds a root-logger filter and a record-factory hook. The hook is needed because a filter on a logger does not run for records from child loggers ([Python logging docs](https://docs.python.org/3/library/logging.html#filter-objects)).
- **Detection is independent of redaction.** `phi_scan` looks for the real synthetic identifiers in `data/golden/patients.json`, the D9 canary and generic patterns. It decodes JSON, so escaped prompt logs are covered. A hit names the file, line and class, never the value. A self-test runs on every scan, so the scanner cannot go blind without failing.
- **#8 eval.** 13 cases in `phi_leak.json`, at least one per channel. A case passes only with 0 hits and a positive control, which means the raw input must have been detected. Replacing `redact_text` with identity fails 11 of the 13.

## Trade-offs

- Label values must look like the identifier (capitalised name words, an id with a digit, a date), and an address needs a house number, capitalised words and a street suffix. So billing prose such as "Member: eligibility ended ..." or "line 1 Office visit ... way" stays intact. The cost: a lowercase name after `Patient:` is caught only by the scanner.
- A bare `name` key is PHI everywhere except the exact tool shapes from `llm/types.py`: a tool spec (`name` + `input_schema`) or a `tool_use` block (`type`, `id`, `name`, `input`). In JSON text, a `"name"` holding one lowercase identifier (e.g. `"get_claim_context"`) is also kept, so a single lowercase word used as a person's name there is caught only by the scanner. `dob`, `member_id` and `patient_*` keys are redacted everywhere.
- Bare names in prose (e.g. "Skyler's knee MRI", "LIN, SKYLER") are caught by the scanner, not the redactor, which only knows `SYN-` and labelled forms. In live output such a name is a correct gate FAIL (R6), not a redaction bug. The scanner flags bare golden first and last names case-insensitively, so an ordinary word that collides with a name would also fail the gate. `BARE_TOKEN_ALLOWLIST` is the reviewed escape hatch.
- `redact_request` does not touch `tools[].description`, `output_schema` or `case_id`. These must only ever hold code constants and claim ids, never data.
- The D11 allowlist is a literal match: a business phone written in another format (`800 555 0140`) is redacted and is also a scanner hit.
- Free text with an unlabelled DOB or an unknown name format is not caught by the redactor. The scanner catches the known synthetic identifiers. The single live run is the only test against real model output.
- `redact_obj` uses `model_copy` with no re-validation, so a placeholder can sit in a typed field such as a date.

## Rejected

- **A third-party OTel exporter or collector.** It needs network and new packages, and P1-2 AC4 rules it out.
- **NER or ML-based PHI detection.** It is not deterministic, needs new dependencies and is not needed for synthetic data with known formats.
- **Redacting inside each caller.** One guard plus one exporter is easier to prove than many call sites.
