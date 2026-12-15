export const REPO = "https://github.com/Devansh0112/RemitWatch";
const BLOB = `${REPO}/blob/main`;
const TREE = `${REPO}/tree/main`;

export const LINKS = {
  repo: REPO,
  problem: `${BLOB}/docs/problem-and-solutions.md`,
  problemGap: `${BLOB}/docs/problem-and-solutions.md#autonomous-denial-resolution-ai-agents`,
  problemVision: `${BLOB}/docs/problem-and-solutions.md#long-term-vision`,
  designDocs: `${TREE}/docs/design`,
  reports: `${TREE}/docs/reports`,
  log: `${BLOB}/LOG.md`,
  schema: `${BLOB}/docs/design/remittance-schema.md`,
  extraction: `${BLOB}/docs/design/extraction-service.md`,
  matcher: `${BLOB}/docs/design/denial-matcher.md`,
  liveRuns: `${BLOB}/docs/reports/live-accuracy-runs.md`,
  opusReport: `${BLOB}/docs/reports/extraction-accuracy-claude-opus-5-5.md`,
  sonnetReport: `${BLOB}/docs/reports/extraction-accuracy-claude-sonnet-5-5.md`,
  golden: `${BLOB}/data/golden/README.md`,
  goldenTest: `${BLOB}/tests/test_golden_matcher.py`,
  eob7: `${BLOB}/data/eobs/CLM-0007.txt`,
  eob19: `${BLOB}/data/eobs/CLM-0019.txt`,
  run19: `${BLOB}/data/eobs/runs/claude-opus-5-5/CLM-0019.json`,
} as const;
