PY ?= .venv/bin/python

.PHONY: venv data eobs test

venv:
	python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"

data:
	$(PY) scripts/generate_golden.py

eobs:
	$(PY) scripts/render_eobs.py

test:
	$(PY) -m pytest -q
