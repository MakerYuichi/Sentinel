# Sentinel — pinned base image (brief section 10: "pinned base image")
FROM python:3.11.9-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

# Bake the Tier 2 embedding model at image-build time.
#
# Without this, every `docker run` re-downloads the ~67 MB ONNX file from
# Hugging Face (observed ~60s per container start). That breaks the
# "docker run should be instant" contract and would fail the 180-second
# gate when `docker run` includes the model fetch. The bake is the fix.
#
# FASTEMBED_CACHE_DIR=/opt/fastembed puts the cache outside /app so a
# `-v $REPO_ROOT:/app` bind-mount (used by ./dev.sh dtest) doesn't shadow
# the baked cache. The model lives at /opt/fastembed regardless of what
# /app contains at runtime.
ENV FASTEMBED_CACHE_DIR=/opt/fastembed
RUN python -c "from fastembed import TextEmbedding; \
               TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/fastembed')"

# Offline at runtime: refuse any network attempt to Hugging Face. If the
# baked model is missing, fastembed will raise instead of silently fetching.
# HF_HUB_OFFLINE is the model-repo fetch flag; TRANSFORMERS_OFFLINE is the
# tokenizer/transformers flag. Both are needed to fully seal the offline path.
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY . .

CMD ["python", "-m", "sentinel", "--bank", "golden", "--seeds", "20", "--sample", "3", "--seed", "0", "--bulk", "5000"]