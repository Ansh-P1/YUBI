FROM python:3.11.9-slim

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    OMP_NUM_THREADS=1

WORKDIR /app

# Dependencies first so source edits do not reinstall them.
COPY requirements.txt .
RUN pip install --only-binary=:all: -r requirements.txt

COPY src/voiceguard/__init__.py src/voiceguard/__init__.py
COPY src/voiceguard/retrieval/__init__.py src/voiceguard/retrieval/embedder.py src/voiceguard/retrieval/
# Pinned revision, verified by SHA-256. Cached unless the downloader changes.
RUN python -c "from voiceguard.retrieval.embedder import default_dir, fetch; fetch(default_dir())"

COPY src ./src
COPY config.yaml .
COPY data/sample ./data/sample

# The model is built here from a fixed seed, so no binary artifact is committed
# and the run step needs no training time.
RUN python -m voiceguard train --out artifacts/model.pkl \
    && useradd --system --uid 10001 auditor \
    && mkdir reports && chown auditor reports

USER auditor
ENTRYPOINT ["python", "-m", "voiceguard"]
CMD ["run", "--input", "data/sample/calls.jsonl", "--out", "reports"]
