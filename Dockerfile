# Sentinel — pinned base image (brief section 10: "pinned base image")
FROM python:3.11.9-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

COPY . .

# Replaced in Phase 4 with the real CLI entrypoint.
CMD ["python", "-c", "print('sentinel: boot ok')"]
