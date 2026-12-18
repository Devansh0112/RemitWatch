from datetime import date
from importlib import resources

import pytest
from pydantic import ValidationError

from remitwatch.reference import (
    CarcInfo,
    CarcTable,
    GroupCodeInfo,
    GroupCodeTable,
    PayerInfo,
    PayerTable,
    RarcTable,
    ReferenceData,
    UnknownCode,
    load_reference_data,
)

D = date(2025, 6, 16)


def test_tables_load_with_versions():
    assert load_reference_data().versions == {"carc": "2026-12-14", "rarc": "2026-12-14", "payers": "2026-12-14"}


def test_tables_ship_in_package():
    assert (resources.files("remitwatch") / "refdata" / "carc.json").is_file()


def test_rarc_kinds():
    ref = load_reference_data()
    assert [ref.rarc(c, on=D).kind for c in ["MA01", "MA18", "M80", "N290"]] == ["alert", "alert", "supplemental", "supplemental"]


def test_carc_categories():
    ref = load_reference_data()
    assert ref.carc("97", on=D).category == "bundling"
    assert ref.carc("45", on=D).category is None
    assert {c: ref.carc(c, on=D).category for c in ["197", "50", "29", "27", "18", "16", "11"]} == {
        "197": "prior_auth", "50": "medical_necessity", "29": "timely_filing",
        "27": "eligibility", "18": "duplicate", "16": "missing_info", "11": "coding_mismatch"}


def test_payers():
    ref = load_reference_data()
    assert [ref.payer(p).timely_filing_days for p in ["PAYER-ACME", "PAYER-BLUEPEAK", "PAYER-NORTHWIND"]] == [180, 90, 365]
    assert ref.payer_by_name("  NORTHWIND   health ").payer_id == "PAYER-NORTHWIND"


def test_unknown_lookups_raise():
    ref = load_reference_data()
    for call in [lambda: ref.carc("999", on=D), lambda: ref.rarc("N999", on=D),
                 lambda: ref.payer("PAYER-NOPE"), lambda: ref.payer_by_name("Nobody")]:
        with pytest.raises(UnknownCode):
            call()


def test_valid_dates_are_inclusive():  # fake table
    row = CarcInfo(code="900", label="x", category=None, valid_from=date(2020, 1, 1), valid_to=date(2020, 12, 31))
    ref = ReferenceData(carc=CarcTable(version="2026-12-14", rows=[row]),
                        rarc=RarcTable(version="2026-12-14", rows=[]),
                        payers=PayerTable(version="2026-12-14", rows=[]))
    assert ref.carc("900", on=date(2020, 12, 31)).code == "900"
    assert ref.carc("900", on=date(2020, 1, 1)).code == "900"
    for d in [date(2019, 12, 31), date(2021, 1, 1)]:
        with pytest.raises(UnknownCode):
            ref.carc("900", on=d)


def test_duplicate_code_rejected():
    row = CarcInfo(code="97", label="x", category="bundling")
    with pytest.raises(ValidationError):
        CarcTable(version="2026-12-14", rows=[row, row])


def test_same_payer_name_under_two_payers_rejected():
    with pytest.raises(ValidationError):
        PayerTable(version="2026-12-14", rows=[
            PayerInfo(payer_id="A", names=["Acme Health"], appeal_window_days=1, timely_filing_days=1),
            PayerInfo(payer_id="B", names=[" ACME  health"], appeal_window_days=1, timely_filing_days=1)])


# ---------- group-code table (OD6): versioned beside CARC/RARC, reported never guessed ----------

def test_group_codes_load_with_their_own_version():
    ref = load_reference_data()
    assert ref.group_codes_version == "2026-12-17"
    assert [ref.group_code(c, on=D).code for c in ["CO", "PR", "OA", "PI", "CR"]] == ["CO", "PR", "OA", "PI", "CR"]
    # versions is unchanged: it feeds MatchResult.table_versions and recorded explain requests (Elena's ruling)
    assert set(ref.versions) == {"carc", "rarc", "payers"}


def test_group_code_table_ships_in_package():
    assert (resources.files("remitwatch") / "refdata" / "group_codes.json").is_file()


@pytest.mark.parametrize("code", ["XX", "co", " CO", "CO ", "C", "", "PRX"])
def test_unknown_group_codes_raise_never_normalised(code):
    with pytest.raises(UnknownCode):
        load_reference_data().group_code(code, on=D)


def test_group_code_window_is_inclusive():  # fake table
    row = GroupCodeInfo(code="ZZ", label="x", valid_from=date(2020, 1, 1), valid_to=date(2020, 12, 31))
    ref = ReferenceData(carc=CarcTable(version="2026-12-14", rows=[]),
                        rarc=RarcTable(version="2026-12-14", rows=[]),
                        payers=PayerTable(version="2026-12-14", rows=[]),
                        group_codes=GroupCodeTable(version="2026-12-17", rows=[row]))
    assert ref.group_code("ZZ", on=date(2020, 1, 1)).code == "ZZ"
    assert ref.group_code("ZZ", on=date(2020, 12, 31)).code == "ZZ"
    for d in [date(2019, 12, 31), date(2021, 1, 1)]:
        with pytest.raises(UnknownCode):
            ref.group_code("ZZ", on=d)


def test_no_group_table_fails_closed():
    # A ReferenceData built without a group table knows no group code: every lookup is unknown (review), never a pass.
    ref = ReferenceData(carc=CarcTable(version="2026-12-14", rows=[]),
                        rarc=RarcTable(version="2026-12-14", rows=[]),
                        payers=PayerTable(version="2026-12-14", rows=[]))
    with pytest.raises(UnknownCode):
        ref.group_code("CO", on=D)
    assert ref.group_codes_version == "none"


def test_duplicate_group_code_rejected():
    row = GroupCodeInfo(code="CO", label="x")
    with pytest.raises(ValidationError):
        GroupCodeTable(version="2026-12-17", rows=[row, row])


def test_group_code_literal_and_table_agree():
    # C->A review #6: the schema's GroupCode Literal and refdata/group_codes.json are two sources of truth. A code
    # added to only one would look accepted by the table and still be dropped as SCHEMA (or the reverse).
    import json
    from typing import get_args

    from remitwatch.models import GroupCode

    raw = json.loads(resources.files("remitwatch.refdata").joinpath("group_codes.json").read_text())
    assert set(get_args(GroupCode)) == {r.code for r in GroupCodeTable.model_validate(raw).rows}


def test_knows_is_exact_and_dateless():
    ref = load_reference_data()
    assert ref.knows("carc", "45") and ref.knows("group_codes", "CO")
    assert not ref.knows("carc", "1977") and not ref.knows("group_codes", "co") and not ref.knows("rarc", "ZZ999")
