EXP ?= default

.PHONY: install db migrate run test ingest eval

install:
	pip install -e ".[dev]"

db:
	docker compose up -d db

migrate:
	alembic upgrade head

run:
	uvicorn trafikrag.api.main:app --reload

test:
	pytest

ingest:
	python -m trafikrag.ingestion.runner --config configs/$(EXP).yaml

eval:
	python -m trafikrag.evaluation.run_eval --config configs/experiments/$(EXP).yaml
