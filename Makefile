.PHONY: dev test lint migrate docker-build docker-run

dev:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 7860

test:
	pytest -v

lint:
	python -m py_compile app/main.py app/core/*.py app/api/v1/*.py app/llm/*.py

migrate:
	alembic upgrade head

docker-build:
	docker build -t ro-luat:latest .

docker-run:
	docker run -p 7860:7860 --env-file .env ro-luat:latest
