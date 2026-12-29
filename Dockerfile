# The web version as one container, without root. The local app doesn't use this: see run.sh
FROM node:22-slim AS page
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --silent
COPY web ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080 PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
COPY pyproject.toml uv.lock README.md alembic.ini ./
COPY desk ./desk
COPY migrations ./migrations
RUN uv sync --frozen --no-dev --all-extras --link-mode copy -q
COPY --from=page /app/web/dist ./web/dist
RUN useradd --system --no-create-home desk
USER desk
EXPOSE 8080
# New tables first, for every team. Then one server: Cloud Run's front end adds the sender's address
CMD ["sh", "-c", "python -m desk.web.admin migrate && exec uvicorn --factory desk.web.app:create_app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips '*' --no-access-log --no-server-header"]
