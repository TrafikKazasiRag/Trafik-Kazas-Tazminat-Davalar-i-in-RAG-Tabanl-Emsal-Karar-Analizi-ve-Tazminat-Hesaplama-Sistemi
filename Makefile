EXP ?= default

.PHONY: install db migrate index facts run web dev test ingest eval

install:
	pip install -e ".[dev]"

db:
	docker compose up -d db

migrate:
	alembic upgrade head

index:
	python scripts/index_corpus.py --config configs/$(or $(CONFIG),mvp).yaml

facts:
	python scripts/load_facts.py

run:
	uvicorn trafikrag.api.main:app --reload

web:
	npm --prefix frontend run dev

dev:
	python scripts/dev.py

test:
	pytest

ingest:
	python -m trafikrag.ingestion.runner --config configs/$(EXP).yaml

eval:
	python -m trafikrag.evaluation.run_eval --config configs/experiments/$(EXP).yaml
