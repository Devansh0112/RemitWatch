PY ?= .venv/bin/python

.PHONY: venv data eobs test eval eval-live

venv:
	python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"

data:
	$(PY) scripts/generate_golden.py

eobs:
	$(PY) scripts/render_eobs.py

test:
	$(PY) -m pytest -q

# Gate 1 eval: fixture replay, no model call. EVAL_ARGS e.g. "--history /tmp/h.csv --out /tmp/o"
eval:
	$(PY) scripts/run_eval.py $(EVAL_ARGS)

# Live Gate 1: also needs EVAL_LIVE_APPROVED=<today> and a "y" at the prompt. Run once, with approval.
eval-live:
	$(PY) scripts/run_eval.py --live $(EVAL_ARGS)
