EXP ?= default
QUESTIONS ?= data/eval/questions.jsonl

.PHONY: install db migrate index facts run dev test ingest eval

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

dev:
	python scripts/dev.py

test:
	pytest

ingest:
	python -m trafikrag.ingestion.runner --config configs/$(EXP).yaml

# Örnek: make eval EXP=c_hybrid QUESTIONS=data/eval/questions.jsonl
eval: EXP = a_naive
eval:
	python -m trafikrag.evaluation.run_eval configs/experiments/$(EXP).yaml $(QUESTIONS)
