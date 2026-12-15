// Generated from data/eobs/CLM-0019.txt and data/eobs/runs/claude-opus-5-5/CLM-0019.json.
// Do not edit by hand. Span offsets index into EOB_TEXT exactly.

export const EOB_TEXT = "Acme Health Plan - Provider Remittance Advice\nRemit date: 06/16/2025     Check: 0004419\nPayer claim control no: PCN0019958466\nClaim: CLM-0019\nPatient: SYN-Avery Silva    Member: M000018\nProvider: SYN RIVERSIDE FAMILY MEDICINE (NPI 0000000102)\nDate of service: 05/12/2025\n\nLn | CPT   | Billed    | Allowed   | Paid      | Grp | Reason | Adj amount | Remark\n1  | 99213 | $150.00   | —         | $0.00     | CO  | 97     | $150.00    | M80\nTotals    | $150.00   |           | $0.00     |\n\nPatient responsibility: $0.00\nThank you for being an Acme Health Plan provider.\n";

export const EOB_SHA256 = "3790e1d5c6d0d92240e4a25ae83729551403d1ad5b9538d2d78d529711066938";

export type ProvenField = { key: string; path: string; value: string; start: number; end: number; text: string };

export const PROVEN_FIELDS: ProvenField[] = [
  {
    "key": "claim_id",
    "path": "claim_id",
    "value": "CLM-0019",
    "start": 133,
    "end": 141,
    "text": "CLM-0019"
  },
  {
    "key": "payer_id",
    "path": "payer_id",
    "value": "PAYER-ACME",
    "start": 0,
    "end": 16,
    "text": "Acme Health Plan"
  },
  {
    "key": "remit_date",
    "path": "remit_date",
    "value": "2025-06-16",
    "start": 58,
    "end": 68,
    "text": "06/16/2025"
  },
  {
    "key": "payer_claim_control_number",
    "path": "payer_claim_control_number",
    "value": "PCN0019958466",
    "start": 112,
    "end": 125,
    "text": "PCN0019958466"
  },
  {
    "key": "cpt",
    "path": "lines[0].cpt",
    "value": "99213",
    "start": 361,
    "end": 366,
    "text": "99213"
  },
  {
    "key": "billed_amount",
    "path": "lines[0].billed_amount",
    "value": "150.00",
    "start": 369,
    "end": 376,
    "text": "$150.00"
  },
  {
    "key": "paid_amount",
    "path": "lines[0].paid_amount",
    "value": "0.00",
    "start": 393,
    "end": 398,
    "text": "$0.00"
  },
  {
    "key": "group_code",
    "path": "lines[0].adjustments[0].group_code",
    "value": "CO",
    "start": 405,
    "end": 407,
    "text": "CO"
  },
  {
    "key": "carc",
    "path": "lines[0].adjustments[0].carc",
    "value": "97",
    "start": 411,
    "end": 413,
    "text": "97"
  },
  {
    "key": "amount",
    "path": "lines[0].adjustments[0].amount",
    "value": "150.00",
    "start": 420,
    "end": 427,
    "text": "$150.00"
  },
  {
    "key": "rarc",
    "path": "lines[0].rarcs[0]",
    "value": "M80",
    "start": 433,
    "end": 436,
    "text": "M80"
  }
];
