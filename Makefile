PY ?= .venv/bin/python

.PHONY: venv data test

venv:
	python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"

data:
	$(PY) scripts/generate_golden.py

test:
	$(PY) -m pytest -q
