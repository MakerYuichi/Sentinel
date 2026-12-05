# Sentinel — pinned base image (brief section 10: "pinned base image")
FROM python:3.11.9-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.lock ./

RUN pip install --no-cache-dir -r requirements.lock

RUN python -c "from sentence_transformers import SentenceTransformer; \
               SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY . .

ENV PYTHONPATH=/app/src

CMD ["python", "-m", "sentinel", "--bank", "golden", "--seeds", "20", "--sample", "3", "--seed", "0", "--bulk", "5000"]
