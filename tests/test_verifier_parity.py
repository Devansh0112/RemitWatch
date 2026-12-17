"""Parity: no check lost in the consolidation (BACKLOG V1-AC5, PLAN section 4 "Moved tests").

Every test that defined a hold on main @0dc6006 (tests/test_checks.py, test_review.py, test_service.py,
test_build.py) still exists somewhere under tests/ (moved is fine). test_check_lines_leaves_whole_review_alone
is retired (OD1: no per-line review). Names are pinned here so the check needs no git history.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RETIRED = {"test_check_lines_leaves_whole_review_alone"}
MAIN_TESTS = {
    "test_checks": [
        "test_oracle_pages_pass_all_checks",
        "test_unbalanced_line_goes_to_review",
        "test_planted_attack_caught",
        "test_unknown_code_goes_to_review",
        "test_dropped_line_fails_totals",
        "test_unparseable_line_value_fails_totals",
        "test_total_quote_not_found",
        "test_no_totals_not_checked",
        "test_null_totals_on_a_page_with_totals_go_to_review",
        "test_adjustment_parts_from_different_lines_go_to_review",
        "test_totals_overcounted_occurrence_on_repeated_value_is_accepted",
        "test_totals_quote_text_absent_still_problem",
        "test_totals_wrong_column_value_still_fails_line_sum",
        "test_field_span_occurrence_rule_unchanged",
    ],
    "test_review": [
        "test_clean_remittance_verifies",
        "test_bad_span_is_reported",
        "test_verify_reports_nested_paths",
        "test_verify_reports_hash_mismatch",
        "test_bad_line_span_moves_line_to_review",
        "test_wrong_source_sends_whole_eob_to_review",
        "test_bad_header_span_sends_whole_eob_to_review",
        "test_assemble_clean",
        "test_line_or_review_returns_line_when_valid",
        "test_missing_carc_sends_only_that_line_to_review",
        "test_all_lines_in_review_keeps_remittance",
        "test_missing_payer_sends_whole_eob_to_review",
        "test_reviewer_fills_missing_carc",
        "test_resolve_review_rejects_line_not_in_review",
        "test_non_ascii_text_keeps_offsets",
        "test_unidentifiable_line_sends_whole_eob_to_review",
        "test_failing_line_moves_and_other_line_stays_ready",
        "test_new_failure_merges_with_existing_review_sorted",
        "test_assemble_refuses_reviewer_proof_on_line",
        "test_assemble_refuses_reviewer_proof_in_header",
        "test_assemble_refuses_reviewer_entry_even_in_broken_line",
        "test_resolve_review_rejects_bad_span",
        "test_resolve_review_rejects_wrong_source",
        "test_assemble_duplicate_line_numbers_go_to_header",
        "test_assemble_non_object_lines_do_not_crash",
        "test_empty_loc_error_uses_remittance_path",
        "test_header_problems_reported_alongside_unidentifiable_line",
        "test_true_is_not_line_one",
    ],
    "test_service": [
        "test_end_to_end_all_pages_with_oracle",
        "test_reader_error_is_page_failure",
        "test_bad_replies_are_page_failures",
        "test_audit_record",
        "test_totals_failure_sends_whole_claim_to_review",
        "test_oracle_reader_unknown_page",
        "test_claude_reader_request_shape",
        "test_claude_reader_bad_stop_reasons",
        "test_unexpected_reader_exception_is_page_failure",
        "test_claim_reported_twice_goes_to_review",
    ],
    "test_build": [
        "test_prove_returns_span_and_parsed_value",
        "test_oracle_clm_0001_assembles_clean",
        "test_all_proofs_are_spans",
        "test_wrong_quote_sends_line_to_review",
        "test_value_disagrees_with_quote",
        "test_unparseable_value",
        "test_unknown_payer_sends_whole_remittance",
        "test_missing_claim_id_quote",
        "test_blank_allowed_passes",
        "test_lines_numbered_in_page_order",
    ],
}


def _defined() -> dict[str, set[str]]:
    """test file stem -> top-level test function names, for every tests/test_*.py."""
    out = {}
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        out[path.stem] = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}
    return out


def test_every_hold_test_still_exists():
    everywhere = set().union(*_defined().values())
    missing = [f"{f}::{n}" for f, ns in MAIN_TESTS.items() for n in ns if n not in everywhere]
    assert missing == []


def test_retired_test_is_gone_only_after_the_move():
    defined = _defined()
    checks_module = ROOT / "remitwatch" / "extractor" / "checks.py"
    if not checks_module.exists():
        assert not RETIRED & set().union(*defined.values())


def test_moved_check_tests_live_in_the_verifier_tests():
    # once extractor/checks.py is deleted, the moved test_checks.py tests sit in the verifier's test files
    if (ROOT / "remitwatch" / "extractor" / "checks.py").exists():
        return
    verifier_tests = set().union(*(ns for f, ns in _defined().items() if f.startswith("test_verifier_")))
    assert [n for n in MAIN_TESTS["test_checks"] if n not in verifier_tests] == []
    assert "test_checks" not in _defined()

