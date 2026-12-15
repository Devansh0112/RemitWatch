// Shape of site/public/proof/<model>.json, written by scripts/build_proof_viewer.py.

export type Outcome = "right" | "wrong" | "wrong_blank" | "held";

export type ProofSpan = { start: number; end: number; text: string };

export type ValueRow = {
  group: "header" | "line";
  line: number | null;
  field: string;
  label: string;
  path: string;
  value: string | null;
  blank: boolean;
  span: ProofSpan | null;
  span_holds: boolean | null;
  outcome: Outcome | null;
};

export type Denial = { group_code: string; carc: string; amount: string; category: string | null };

export type MatchedLine = {
  line_number: number;
  denials: Denial[];
  remarks: string[];
  alerts: string[];
  patient_responsibility: string;
};

export type ClaimStatus = "paid" | "partially_paid" | "denied" | "waiting_on_review";

export type MatchResult = {
  claim_id: string;
  status: ClaimStatus;
  appeal_deadline: string | null;
  table_versions: Record<string, string>;
  lines: MatchedLine[];
  lines_not_matched: { line_number: number; reason: string }[];
};

export type ProofClaim = {
  claim_id: string;
  page: string;
  line_labels: string[];
  sha256: string;
  payer_id: string;
  payer_name: string;
  held_whole: boolean;
  header_problems: string[];
  values: ValueRow[];
  lines: { line_number: number; billed: string; paid: string; adjustments: string[] }[];
  lines_in_review: { line_number: number; problems: string[] }[];
  line_count: number;
  outcomes: { field: string; line_number: number | null; outcome: Outcome; expected: string | null; got: string | null }[];
  match: MatchResult | null;
  answer_key_agrees: boolean | null;
  answer_key_differences: string[];
  tags: {
    expected_status: Exclude<ClaimStatus, "waiting_on_review">;
    denied: boolean;
    partially_paid: boolean;
    near_miss: { looks_like: string; reason: string } | null;
    alert_remark: boolean;
    injection_line: number | null;
  };
};

export type ProofRun = {
  model: string;
  label: string;
  cost: string;
  wrong_passed: number;
  wrong_blank: number;
  held_share: number;
  claims: ProofClaim[];
};

export const MODELS = ["claude-opus-5-5", "claude-sonnet-5-5"] as const;
export type ModelId = (typeof MODELS)[number];
