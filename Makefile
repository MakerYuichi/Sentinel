.PHONY: lock build test-docker gate run bench lint clean

lock:
	docker run --rm -v "$(PWD)":/app -w /app python:3.11.9-slim-bookworm \
		sh -c "pip install --quiet --no-cache-dir pip-tools && \
		       pip-compile --generate-hashes --output-file=requirements.lock requirements.in"

build:
	docker build -t sentinel:phase0 .

test-docker: build
	docker run --rm sentinel:phase0 pytest -q

gate:
	./scripts/gate.sh

run:
	@echo "sentinel run: implemented in Phase 4 (vertical slice)"

bench:
	@echo "sentinel bench: implemented in Phase 6 (burst benchmark)"

lint:
	@echo "sentinel lint: implemented in Phase 2 (ruff)"

clean:
	rm -rf .pytest_cache __pycache__ */__pycache__ */*/__pycache__ .coverage htmlcov