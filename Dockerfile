# --- Stage 1: Build React (Vite) frontend ---
FROM node:20-alpine AS frontend-builder

WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Empty VITE_API_BASE_URL => same-origin API calls (no CORS needed)
ENV VITE_API_BASE_URL=""
RUN npm run build

# --- Stage 2: FastAPI backend + built React static files ---
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_CACHE_HOME=/opt/cache \
    CHROMA_PERSIST_DIR=/app/chroma_db \
    PORT=7860

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download and validate ChromaDB's built-in ONNX all-MiniLM-L6-v2 model
# into a world-readable cache path so non-root hosts (e.g. HF Spaces UID 1000) work cleanly
RUN mkdir -p /opt/cache /app/chroma_db \
    && python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction; ef = DefaultEmbeddingFunction(); ef(['warmup'])" \
    && chmod -R a+rX /opt/cache \
    && chmod -R a+rwx /app/chroma_db

COPY backend/app ./app
COPY --from=frontend-builder /frontend/dist ./static

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
