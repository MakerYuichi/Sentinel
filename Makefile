.PHONY: lock build test-docker test gate run bench lint clean help

help:
	./dev.sh help

lock:
	./dev.sh lock

build:
	./dev.sh build

test:
	./dev.sh test

test-docker: test

gate:
	./dev.sh gate

run:
	./dev.sh run

bench:
	./dev.sh bench

tier-ablation:
	./dev.sh tier-ablation

calibrate:
	./dev.sh calibrate
	
lint:
	@echo "sentinel lint: implemented in Phase 2 (ruff)"

clean:
	./dev.sh clean

bench:
	./dev.sh bench