"""Generate the RemitWatch golden dataset.

Synthetic data only. Every name is prefixed "SYN-" so it can never be
mistaken for a real person. Treat the output as if it were PHI anyway.

Determinism rules (so regeneration is byte-identical):
- one random.Random(SEED) instance, consumed in a fixed order
- no date.today(), no uuid4(), no set iteration
- JSON written with sorted keys, fixed indent, trailing newline
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from remitwatch.models import (
    CARC_CATEGORY,
    Adjustment,
    AnswerKey,
    AnswerKeySummary,
    ExpectedClaim,
    ExpectedDenial,
    ExpectedLine,
    Claim,
    ClaimLine,
    Rarc,
    Remittance,
    RemitLine,
)

SEED = 20261209
# Claims/patients 31-50 draw from their own RNG so 1-30 stay byte-identical
# to the original 30-claim release.
EXTENSION_SEED = SEED + 1
N_ORIGINAL = 30
N_PATIENTS = 50
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "golden"

FIRST_NAMES = [
    "Avery", "Jordan", "Riley", "Casey", "Morgan", "Quinn", "Rowan", "Sage",
    "Parker", "Emerson", "Hayden", "Reese", "Skyler", "Dakota", "Finley",
]
LAST_NAMES = [
    "Lin", "Okafor", "Novak", "Haddad", "Silva", "Brandt", "Kowalski",
    "Mendez", "Ito", "Larsen", "Achebe", "Duarte", "Fischer", "Rahman",
]
PAYERS = ["PAYER-ACME", "PAYER-BLUEPEAK", "PAYER-NORTHWIND"]

# Timely-filing limit in days from date of service, per (fake) payer.
FILING_LIMIT_DAYS = {"PAYER-ACME": 180, "PAYER-BLUEPEAK": 90, "PAYER-NORTHWIND": 365}

# Fake NPIs start with 0. Real NPIs start with 1 or 2, so these can never collide.
PROVIDER_NPIS = ["0000000101", "0000000102", "0000000103"]

# Patient whose only coverage ends mid-2025 (used by the CO-27 denial).
TERMINATED_PATIENT_INDEX = 27
TERMINATED_END = date(2025, 6, 30)

# CPT -> (billed, allowed). Allowed is the same for every payer, to keep it simple.
FEES: dict[str, tuple[str, str]] = {
    "99213": ("150.00", "92.00"),    # office visit, est. patient, low
    "99214": ("220.00", "131.00"),   # office visit, est. patient, moderate
    "20610": ("210.00", "118.00"),   # major joint injection/aspiration
    "73721": ("1450.00", "612.00"),  # MRI lower-extremity joint, w/o contrast
    "82306": ("68.00", "41.00"),     # vitamin D, 25-hydroxy
    "71046": ("120.00", "38.00"),    # chest x-ray, 2 views
    "99396": ("300.00", "165.00"),   # preventive visit, est. patient, 40-64
    "80053": ("75.00", "14.00"),     # comprehensive metabolic panel
    "85025": ("45.00", "10.00"),     # CBC with differential
    "36415": ("25.00", "3.00"),      # venipuncture
    "93000": ("80.00", "17.00"),     # ECG, 12-lead, with interpretation
    "97110": ("95.00", "31.00"),     # therapeutic exercise, per 15 min
}


def money(x: str | Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"))


# ---------------------------------------------------------------- patients

def make_patients(rng: random.Random, first_no: int, last_no: int) -> list[dict]:
    patients = []
    for i in range(first_no, last_no + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        dob = date(rng.randint(1945, 2005), rng.randint(1, 12), rng.randint(1, 28))
        sex = rng.choice(["F", "M"])
        payer = rng.choice(PAYERS)
        coverage = {
            "payer_id": payer,
            "member_id": f"M{i:06d}",
            "start": "2024-01-01",
            "end": None,
        }
        if i == TERMINATED_PATIENT_INDEX:
            coverage["end"] = TERMINATED_END.isoformat()
        patients.append(
            {
                "patient_ref": f"PT-{i:03d}",
                "name": f"SYN-{first} {last}",
                "dob": dob.isoformat(),
                "sex": sex,
                "coverages": [coverage],
            }
        )
    return patients


# ---------------------------------------------------------------- claim specs

@dataclass
class LineSpec:
    cpt: str
    icd10: list[str]
    modifiers: list[str] = field(default_factory=list)
    units: int = 1
    # Remittance outcome for this line. Exactly one of these styles:
    denial: tuple[str, str] | None = None          # (group_code, carc): full denial
    patient_resp: list[tuple[str, str]] = field(default_factory=list)  # [(carc, amount)] PR adjustments
    rarcs: list[tuple[str, str]] = field(default_factory=list)  # [(code, kind)]


@dataclass
class ClaimSpec:
    claim_no: int
    patient_no: int
    dos: date
    submitted: date
    lines: list[LineSpec]
    prior_auth_number: str | None = None
    scenario: str = "clean"  # short label, used by README/answer key later


def denial_specs(patients: list[dict]) -> list[ClaimSpec]:
    """The 8 planted denials plus the 2 clean 'anchor' claims they depend on."""
    payer_of = {i + 1: p["coverages"][0]["payer_id"] for i, p in enumerate(patients)}

    # CO-29: submitted 30 days after this payer's filing limit.
    co29_dos = date(2025, 1, 15)
    co29_limit = FILING_LIMIT_DAYS[payer_of[10]]
    co29_submitted = co29_dos + timedelta(days=co29_limit + 30)

    return [
        # 1. CO-197: advanced imaging without prior auth on the claim.
        ClaimSpec(3, 3, date(2025, 2, 11), date(2025, 2, 18),
                  [LineSpec("73721", ["M25.561"], denial=("CO", "197"))],
                  prior_auth_number=None, scenario="CO-197"),
        # 2. CO-50: vitamin D screening with only a routine-exam diagnosis.
        ClaimSpec(6, 6, date(2025, 3, 3), date(2025, 3, 7),
                  [LineSpec("82306", ["Z00.00"], denial=("CO", "50"))],
                  scenario="CO-50"),
        # 3. CO-29: filed after the payer's timely-filing limit.
        ClaimSpec(10, 10, co29_dos, co29_submitted,
                  [LineSpec("99214", ["J06.9"], denial=("CO", "29"))],
                  scenario="CO-29"),
        # Anchor A (clean): the original that claim 14 duplicates.
        ClaimSpec(13, 13, date(2025, 3, 4), date(2025, 3, 10),
                  [LineSpec("99214", ["I10"], patient_resp=[("3", "30.00")])],
                  scenario="clean-anchor-duplicate-original"),
        # 4. OA-18: exact duplicate of claim 13 (same patient, DOS, line).
        ClaimSpec(14, 13, date(2025, 3, 4), date(2025, 4, 21),
                  [LineSpec("99214", ["I10"], denial=("OA", "18"))],
                  scenario="OA-18"),
        # Anchor B (clean): joint injection, adjudicated before claim 19.
        ClaimSpec(18, 18, date(2025, 5, 12), date(2025, 5, 13),
                  [LineSpec("20610", ["M17.11"])],
                  scenario="clean-anchor-bundle-primary"),
        # 5. CO-97 + M80: same-day E/M without modifier 25, bundled into 20610.
        ClaimSpec(19, 18, date(2025, 5, 12), date(2025, 6, 2),
                  [LineSpec("99213", ["M17.11"], denial=("CO", "97"),
                            rarcs=[("M80", "supplemental")])],
                  scenario="CO-97"),
        # 6. CO-16 + N290: rendering provider identifier missing.
        ClaimSpec(22, 22, date(2025, 6, 9), date(2025, 6, 12),
                  [LineSpec("99213", ["E11.9"], denial=("CO", "16"),
                            rarcs=[("N290", "supplemental")])],
                  scenario="CO-16"),
        # 7. CO-11: chest x-ray billed with an ankle-sprain diagnosis.
        ClaimSpec(25, 25, date(2025, 7, 1), date(2025, 7, 3),
                  [LineSpec("71046", ["S93.401A"], denial=("CO", "11"))],
                  scenario="CO-11"),
        # 8. CO-27: PT-027's coverage ended 2025-06-30; service is after that.
        ClaimSpec(27, 27, date(2025, 8, 14), date(2025, 8, 20),
                  [LineSpec("99213", ["I10"], denial=("CO", "27"))],
                  scenario="CO-27"),
    ]


def clean_specs(rng: random.Random) -> list[ClaimSpec]:
    """20 clean claims (plus the 2 anchors above = 22). Each carries traps that
    must NOT be read as denials: CO-45 on every paid line, PR-1/2/3, alert RARCs.
    CLM-0008 is the one partially paid claim (one paid line, one denied line).

    patient_resp amounts: a fixed "30.00", or "20%" meaning 20% of allowed.
    """
    L = LineSpec
    plan: dict[int, tuple[str, list[LineSpec]]] = {
        1:  ("PR-3 copay", [L("99213", ["I10"], patient_resp=[("3", "25.00")])]),
        2:  ("PR-2 coinsurance, 3 lines", [
                L("99214", ["E11.9"], patient_resp=[("2", "20%")]),
                L("80053", ["E11.9"], patient_resp=[("2", "20%")]),
                L("36415", ["E11.9"])]),
        4:  ("PR-1 deductible", [
                L("99213", ["M54.50"], patient_resp=[("1", "60.00")]),
                L("97110", ["M54.50"], units=2)]),
        5:  ("CO-45 only + MA01 alert", [
                L("99396", ["Z00.00"], rarcs=[("MA01", "alert")])]),
        7:  ("PR-3 copay, 2 lines", [
                L("99214", ["I10"], patient_resp=[("3", "40.00")]),
                L("93000", ["I10"])]),
        8:  ("PARTIALLY PAID: line 2 denied CO-50", [
                L("99214", ["I10"], patient_resp=[("3", "30.00")]),
                L("82306", ["Z00.00"], denial=("CO", "50"))]),
        9:  ("PR-1 + PR-2 on one line", [
                L("99214", ["E11.9"], patient_resp=[("1", "50.00"), ("2", "16.20")])]),
        11: ("PR-2 + MA18 alert", [
                L("99213", ["J06.9"], patient_resp=[("2", "20%")],
                  rarcs=[("MA18", "alert")])]),
        12: ("CO-45 only, labs", [L("85025", ["D64.9"]), L("36415", ["D64.9"])]),
        15: ("PR-3 copay", [L("99213", ["J06.9"], patient_resp=[("3", "25.00")])]),
        16: ("PR-2 coinsurance, multi-unit", [
                L("97110", ["M54.50"], units=3, patient_resp=[("2", "20%")])]),
        17: ("CO-45 only", [L("99214", ["E11.9"])]),
        20: ("PR-1 deductible", [L("99396", ["Z00.00"], patient_resp=[("1", "100.00")])]),
        21: ("PR-3 copay, 2 lines", [
                L("99213", ["I10"], patient_resp=[("3", "25.00")]),
                L("93000", ["R00.0"])]),
        23: ("PR-2 coinsurance", [L("99214", ["I10"], patient_resp=[("2", "20%")])]),
        24: ("CO-45 only", [L("80053", ["E11.9"]), L("36415", ["E11.9"])]),
        26: ("PR-3 copay", [L("99213", ["M54.50"], patient_resp=[("3", "30.00")])]),
        28: ("PR-1 deductible", [L("99214", ["J06.9"], patient_resp=[("1", "75.00")])]),
        29: ("PR-2 coinsurance", [L("99213", ["E11.9"], patient_resp=[("2", "20%")])]),
        30: ("PR-3 copay + MA01 alert", [
                L("99214", ["I10"], patient_resp=[("3", "40.00")],
                  rarcs=[("MA01", "alert")])]),
    }
    specs = []
    for claim_no, (label, lines) in plan.items():
        dos = date(2025, 1, 1) + timedelta(days=rng.randint(0, 330))
        submitted = dos + timedelta(days=rng.randint(1, 14))  # within every filing limit
        specs.append(ClaimSpec(claim_no, claim_no, dos, submitted, lines,
                               scenario=f"clean: {label}"))
    return specs


def extension_specs(patients: list[dict], rng: random.Random) -> list[ClaimSpec]:
    """Claims 31-50: all paid. Mostly near-misses that look like a planted
    denial but must NOT be scored as one, plus more PR/CO-45/alert traps."""
    L = LineSpec
    payer_of = {i + 1: p["coverages"][0]["payer_id"] for i, p in enumerate(patients)}

    # Near-miss for CO-29: filed 5 days BEFORE this payer's limit.
    tf_dos = date(2025, 2, 3)
    tf_submitted = tf_dos + timedelta(days=FILING_LIMIT_DAYS[payer_of[35]] - 5)

    fixed = [
        # Near-miss duplicate pair: same patient + CPT, different dates (31 and 44).
        ClaimSpec(31, 31, date(2025, 4, 8), date(2025, 4, 11),
                  [L("99213", ["I10"], patient_resp=[("3", "25.00")])],
                  scenario="clean: PR-3 copay (first of same-patient pair)"),
        # Near-miss for CO-197: MRI WITH a prior auth number on file.
        ClaimSpec(32, 32, date(2025, 3, 17), date(2025, 3, 20),
                  [L("73721", ["M25.561"], patient_resp=[("1", "200.00")])],
                  prior_auth_number="PA0000032", scenario="clean: MRI with prior auth"),
        # Near-miss for CO-97: same-day E/M WITH modifier 25, both paid.
        ClaimSpec(33, 33, date(2025, 5, 6), date(2025, 5, 9),
                  [L("20610", ["M17.11"], patient_resp=[("2", "20%")]),
                   L("99213", ["M17.11"], modifiers=["25"], patient_resp=[("2", "20%")])],
                  scenario="clean: E/M with modifier 25 + injection"),
        # Near-miss for CO-27: PT-027 seen BEFORE coverage ended 2025-06-30.
        ClaimSpec(34, 27, date(2025, 5, 20), date(2025, 5, 23),
                  [L("99213", ["I10"], patient_resp=[("3", "25.00")])],
                  scenario="clean: PT-027 before coverage end"),
        ClaimSpec(35, 35, tf_dos, tf_submitted,
                  [L("99214", ["J06.9"], patient_resp=[("2", "20%")])],
                  scenario="clean: filed 5 days inside timely-filing limit"),
        # Near-miss for CO-50: vitamin D WITH a deficiency diagnosis.
        ClaimSpec(37, 37, date(2025, 6, 16), date(2025, 6, 18),
                  [L("82306", ["E55.9"], patient_resp=[("2", "20%")])],
                  scenario="clean: vitamin D with supporting diagnosis"),
        # Near-miss for CO-11: chest x-ray with a matching diagnosis (cough).
        ClaimSpec(38, 38, date(2025, 7, 2), date(2025, 7, 7),
                  [L("71046", ["R05.9"])],
                  scenario="clean: chest x-ray with matching diagnosis"),
        ClaimSpec(44, 31, date(2025, 4, 22), date(2025, 4, 25),
                  [L("99213", ["I10"], patient_resp=[("3", "25.00")])],
                  scenario="clean: same patient + CPT as CLM-0031, new date"),
    ]

    plan: dict[int, tuple[str, list[LineSpec]]] = {
        36: ("CO-45 only, 3 labs", [
                L("80053", ["E11.9"]), L("85025", ["E11.9"]), L("36415", ["E11.9"])]),
        39: ("CO-45 only + MA01 alert", [
                L("99396", ["Z00.00"], rarcs=[("MA01", "alert")])]),
        40: ("PR-1 deductible, multi-unit", [
                L("97110", ["M54.50"], units=4, patient_resp=[("1", "50.00")])]),
        41: ("PR-1 + PR-2 on line 1, 2 lines", [
                L("99214", ["I10"], patient_resp=[("1", "40.00"), ("2", "20%")]),
                L("93000", ["I10"])]),
        42: ("PR-2 + MA18 alert", [
                L("99213", ["E11.9"], patient_resp=[("2", "20%")],
                  rarcs=[("MA18", "alert")])]),
        43: ("PR-3 copay", [L("99214", ["E11.9"], patient_resp=[("3", "40.00")])]),
        45: ("CO-45 only, injection", [L("20610", ["M17.11"])]),
        46: ("PR-3 copay, 3 lines", [
                L("99213", ["D64.9"], patient_resp=[("3", "25.00")]),
                L("85025", ["D64.9"]), L("36415", ["D64.9"])]),
        47: ("PR-2 coinsurance", [L("99214", ["J06.9"], patient_resp=[("2", "20%")])]),
        48: ("PR-1 deductible", [L("99396", ["Z00.00"], patient_resp=[("1", "100.00")])]),
        49: ("CO-45 only, ECG", [L("93000", ["R00.0"])]),
        50: ("PR-3 copay + MA01 alert", [
                L("99213", ["I10"], patient_resp=[("3", "30.00")],
                  rarcs=[("MA01", "alert")])]),
    }
    specs = list(fixed)
    for claim_no, (label, lines) in plan.items():
        dos = date(2025, 1, 1) + timedelta(days=rng.randint(0, 330))
        submitted = dos + timedelta(days=rng.randint(1, 14))  # within every filing limit
        specs.append(ClaimSpec(claim_no, claim_no, dos, submitted, lines,
                               scenario=f"clean: {label}"))
    return sorted(specs, key=lambda s: s.claim_no)


# ---------------------------------------------------------------- builders

def build_claim(spec: ClaimSpec, patients: list[dict], rng: random.Random) -> Claim:
    payer = patients[spec.patient_no - 1]["coverages"][0]["payer_id"]
    return Claim(
        claim_id=f"CLM-{spec.claim_no:04d}",
        patient_ref=f"PT-{spec.patient_no:03d}",
        payer_id=payer,
        provider_npi=rng.choice(PROVIDER_NPIS),
        date_of_service=spec.dos,
        submitted_date=spec.submitted,
        prior_auth_number=spec.prior_auth_number,
        lines=[
            ClaimLine(
                line_number=n,
                cpt=ls.cpt,
                icd10=ls.icd10,
                modifiers=ls.modifiers,
                units=ls.units,
                billed_amount=money(FEES[ls.cpt][0]) * ls.units,
            )
            for n, ls in enumerate(spec.lines, start=1)
        ],
    )


def pr_amounts(ls: LineSpec) -> list[tuple[str, Decimal]]:
    """Resolve patient_resp specs to (carc, amount). "20%" = 20% of allowed."""
    allowed = money(FEES[ls.cpt][1]) * ls.units
    out = []
    for carc, amt in ls.patient_resp:
        if amt.endswith("%"):
            value = (allowed * Decimal(amt[:-1]) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        else:
            value = money(amt)
        out.append((carc, value))
    return out


def build_remit_line(n: int, ls: LineSpec) -> RemitLine:
    billed = money(FEES[ls.cpt][0]) * ls.units
    rarcs = [Rarc(code=c, kind=k) for c, k in ls.rarcs]

    if ls.denial is not None:
        group, carc = ls.denial
        return RemitLine(
            line_number=n, cpt=ls.cpt, billed_amount=billed,
            paid_amount=money("0"), allowed_amount=money("0"),
            adjustments=[Adjustment(group_code=group, carc=carc, amount=billed)],
            rarcs=rarcs,
        )

    allowed = money(FEES[ls.cpt][1]) * ls.units
    adjustments = [Adjustment(group_code="CO", carc="45", amount=billed - allowed)]
    pr_total = money("0")
    for carc, value in pr_amounts(ls):
        adjustments.append(Adjustment(group_code="PR", carc=carc, amount=value))
        pr_total += value
    assert pr_total <= allowed, f"{ls.cpt}: patient resp {pr_total} > allowed {allowed}"
    return RemitLine(
        line_number=n, cpt=ls.cpt, billed_amount=billed,
        paid_amount=allowed - pr_total, allowed_amount=allowed,
        adjustments=adjustments, rarcs=rarcs,
    )


def remit_date_for(spec: ClaimSpec) -> date:
    """10-24 days after submission. Derived from claim_no, not the RNG, so
    adding this field didn't shift any other random value."""
    return spec.submitted + timedelta(days=10 + spec.claim_no % 15)


def build_remittance(spec: ClaimSpec, patients: list[dict], rng: random.Random) -> Remittance:
    return Remittance(
        claim_id=f"CLM-{spec.claim_no:04d}",
        payer_id=patients[spec.patient_no - 1]["coverages"][0]["payer_id"],
        remit_date=remit_date_for(spec),
        payer_claim_control_number=f"PCN{spec.claim_no:04d}{rng.randint(100000, 999999)}",
        lines=[build_remit_line(n, ls) for n, ls in enumerate(spec.lines, start=1)],
    )


# ---------------------------------------------------------------- answer key

def build_answer_key(specs: list[ClaimSpec]) -> AnswerKey:
    """Derived from the planted specs, NOT by re-reading the remittances, so a
    bug in the remittance builder shows up as a mismatch instead of being
    copied into the ground truth."""
    claims: dict[str, ExpectedClaim] = {}
    for spec in specs:
        lines = []
        for n, ls in enumerate(spec.lines, start=1):
            denial = None
            if ls.denial is not None:
                group, carc = ls.denial
                denial = ExpectedDenial(
                    group_code=group,
                    carc=carc,
                    rarcs=[c for c, kind in ls.rarcs if kind == "supplemental"],
                    category=CARC_CATEGORY[carc],
                )
            pr = sum((v for _, v in pr_amounts(ls)), money("0"))
            lines.append(ExpectedLine(line_number=n, denial=denial, patient_responsibility=pr))
        n_denied = sum(1 for l in lines if l.denial is not None)
        status = ("denied" if n_denied == len(lines)
                  else "partially_paid" if n_denied else "paid")
        claims[f"CLM-{spec.claim_no:04d}"] = ExpectedClaim(status=status, lines=lines)

    statuses = [c.status for c in claims.values()]
    return AnswerKey(
        version=1,
        summary=AnswerKeySummary(
            claims=len(claims),
            paid=statuses.count("paid"),
            partially_paid=statuses.count("partially_paid"),
            denied=statuses.count("denied"),
            denied_lines=sum(1 for c in claims.values() for l in c.lines if l.denial),
        ),
        claims=claims,
    )


# ---------------------------------------------------------------- output

def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the golden dataset.")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    out_dir: Path = parser.parse_args().out_dir

    # Original 30: same RNG, same consumption order as the first release.
    rng = random.Random(SEED)
    patients = make_patients(rng, 1, N_ORIGINAL)
    specs = sorted(denial_specs(patients) + clean_specs(rng), key=lambda s: s.claim_no)
    assert [s.claim_no for s in specs] == list(range(1, N_ORIGINAL + 1))
    claims = [build_claim(s, patients, rng) for s in specs]
    remits = [build_remittance(s, patients, rng) for s in specs]

    # Extension 31-50: separate RNG, consumed only after the original 30.
    ext_rng = random.Random(EXTENSION_SEED)
    patients += make_patients(ext_rng, N_ORIGINAL + 1, N_PATIENTS)
    ext = extension_specs(patients, ext_rng)
    assert [s.claim_no for s in ext] == list(range(N_ORIGINAL + 1, N_PATIENTS + 1))
    claims += [build_claim(s, patients, ext_rng) for s in ext]
    remits += [build_remittance(s, patients, ext_rng) for s in ext]
    specs += ext

    write_json(out_dir / "patients.json", patients)
    write_json(out_dir / "claims.json", [c.model_dump(mode="json") for c in claims])
    write_json(out_dir / "remittances.json", [r.model_dump(mode="json") for r in remits])
    key = build_answer_key(specs)
    write_json(out_dir / "expected.json", key.model_dump(mode="json"))
    s = key.summary
    print(f"wrote {len(patients)} patients, {len(claims)} claims, {len(remits)} remittances; "
          f"key: {s.paid} paid, {s.partially_paid} partially_paid, {s.denied} denied "
          f"({s.denied_lines} denied lines)")


if __name__ == "__main__":
    main()
