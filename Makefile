.PHONY: setup migrate seed run test

PYTHON ?= python
ifeq ($(OS),Windows_NT)
VENV_PYTHON ?= .venv/Scripts/python.exe
else
VENV_PYTHON ?= .venv/bin/python
endif

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install -r requirements.txt -r tests/public/requirements.txt

migrate:
	$(VENV_PYTHON) -m alembic upgrade head

seed:
	$(VENV_PYTHON) seed/load_seed.py

run:
	$(VENV_PYTHON) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

test:
	$(VENV_PYTHON) -m pytest tests/unit -q
	$(VENV_PYTHON) -m pytest tests/integration -q
	$(VENV_PYTHON) -m pytest tests/public -q
