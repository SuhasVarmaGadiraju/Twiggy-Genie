# Stage 1: Build React + Vite production bundle (no secrets passed)
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: Unified FastAPI + MCP + Genie + React runtime
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST_DIR=/app/frontend_dist \
    DATASET_DIR=/app/twiggy_genie_v1

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY twiggy_genie_v1/ ./twiggy_genie_v1/
COPY --from=frontend-builder /frontend/dist ./frontend_dist

RUN addgroup --system app && adduser --system --ingroup app appuser \
    && chown -R appuser:app /app

USER appuser
WORKDIR /app/backend

EXPOSE 8000

CMD ["python", "scripts/start_prod.py"]
