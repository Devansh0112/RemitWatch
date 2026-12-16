# The interpreter: this checkout's .venv if it has one, else python3. Override with PY=/path/to/python.
# Every recipe quotes "$(PY)" so a path with spaces (e.g. ".../Claude files/...") is passed unsplit.
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: venv data eobs test eval eval-live

venv:
	python3 -m venv .venv
	".venv/bin/python" -m pip install -q -e ".[dev]"

data:
	"$(PY)" scripts/generate_golden.py

eobs:
	"$(PY)" scripts/render_eobs.py

# PYTHONPATH=. so a git worktree tests its own code, not the editable install's checkout.
test:
	PYTHONPATH=. "$(PY)" -m pytest -q

# Gate 1 eval, no model call: fixture replay by default; REPLAY=evals/recordings/<run_id> replays a recorded
# live run (extraction + explainer) at $0. EVAL_ARGS e.g. "--history /tmp/h.csv --out /tmp/o"
eval:
	"$(PY)" scripts/run_eval.py $(if $(REPLAY),--replay "$(REPLAY)") $(EVAL_ARGS)

# Live Gate 1: also needs EVAL_LIVE_APPROVED=<today> and a "y" at the prompt. Run once, with approval.
# Every call is recorded to evals/recordings/<run_id>/ for $0 replays.
eval-live:
	"$(PY)" scripts/run_eval.py --live $(EVAL_ARGS)
