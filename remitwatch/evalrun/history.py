"""Append-only run history (PLAN section 3.5; owner SWE-B). WP-0 holds only the header contract."""

from __future__ import annotations

HISTORY_HEADER = (
    "timestamp_utc,git_sha,git_dirty,subject,mode,model,cases,field_accuracy,extraction_wrong_passed,"
    "extraction_wrong_blank,extraction_held_share,match_accuracy_claims,match_accuracy_lines,"
    "explain_pass_rate,phi_leaks,runaway_pass,cost_usd,notes"
)
