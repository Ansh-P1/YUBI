IMAGE := voiceguard:0.1.0
# On Linux, write reports as the calling user. Harmless to omit elsewhere.
USERFLAG := $(shell command -v id >/dev/null 2>&1 && echo --user $$(id -u):$$(id -g))

.PHONY: run build test bench data ui embedder compare

build:
	docker build -t $(IMAGE) .

run: build
	mkdir -p reports
	docker run --rm --network none $(USERFLAG) -v "$(CURDIR)/reports:/app/reports" $(IMAGE)

test:
	python -m pytest --cov=voiceguard --cov-report=term-missing

bench:
	PYTHONPATH=src python -m voiceguard bench --out docs/benchmark.md

data:
	PYTHONPATH=src python -m voiceguard gen --n 5000 --seed 42 --out data/

ui:
	streamlit run ui/app.py

embedder:
	PYTHONPATH=src python -m voiceguard fetch-embedder

compare: embedder
	PYTHONPATH=src python -m voiceguard.compare
