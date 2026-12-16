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
- **The guard is the only outbound path.** `RedactingClient` redacts, records the redacted request in `PromptLog` and opens span `llm.{purpose}` with ids, model and token counts only.
- **Tracing redacts twice.** `SpanHandle.set` takes scalars only and redacts strings on the way in. The custom JSONL exporter redacts them again on the way out. It is the only code that writes trace files. The module keeps its own `TracerProvider`, never the global one, and turns off the SDK's own exception recording, which would store the raw message. `fail()` stores a redacted type and message instead.
- **Logs.** `install_log_redaction` adds a root-logger filter and a record-factory hook. The hook is needed because a filter on a logger does not run for records from child loggers ([Python logging docs](https://docs.python.org/3/library/logging.html#filter-objects)).
- **Detection is independent of redaction.** `phi_scan` looks for the real synthetic identifiers in `data/golden/patients.json`, the D9 canary and generic patterns. It decodes JSON, so escaped prompt logs are covered. A hit names the file, line and class, never the value. A self-test runs on every scan, so the scanner cannot go blind without failing.
- **#8 eval.** 13 cases in `phi_leak.json`, at least one per channel. A case passes only with 0 hits and a positive control, which means the raw input must have been detected. Replacing `redact_text` with identity fails 11 of the 13.

## Trade-offs

- Regex redaction over-redacts. A label's value runs to the next double space, so a single-spaced line after `Patient:` loses more text than the name. We accept losing text over leaking it.
- Free text with an unlabelled DOB or an unknown name format is not caught by the redactor. The scanner catches the known synthetic identifiers. The single live run is the only test against real model output.
- `redact_obj` uses `model_copy` with no re-validation, so a placeholder can sit in a typed field such as a date.

## Rejected

- **A third-party OTel exporter or collector.** It needs network and new packages, and P1-2 AC4 rules it out.
- **NER or ML-based PHI detection.** It is not deterministic, needs new dependencies and is not needed for synthetic data with known formats.
- **Redacting inside each caller.** One guard plus one exporter is easier to prove than many call sites.
