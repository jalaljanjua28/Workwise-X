.PHONY: install test coverage catalog lint verify browser-smoke deploy-smoke run package

install:
	python -m pip install -r requirements-dev.txt

test:
	python -m pytest -q

coverage:
	python -m pytest --cov=app --cov-report=term-missing -q

catalog:
	python scripts/validate_catalog.py

lint:
	ruff check app tests scripts

verify:
	python scripts/verify_package.py

browser-smoke:
	python scripts/browser_smoke.py

deploy-smoke:
	python scripts/deploy_smoke.py

run:
	uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload

package: test catalog lint verify browser-smoke deploy-smoke
