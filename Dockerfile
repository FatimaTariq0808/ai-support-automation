# Two stages: the first installs dependencies, the second is the small image that runs.
FROM python:3.13-slim AS build
WORKDIR /app
RUN python -m venv /venv
COPY requirements.txt .
RUN /venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.13-slim
ENV PATH="/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
# Run as an ordinary user: a bug in the app then can't take over the container.
RUN useradd --create-home --uid 10001 app
COPY --from=build /venv /venv
COPY alembic.ini docker-entrypoint.sh ./
COPY alembic alembic
COPY app app
COPY scripts scripts
COPY knowledge_base knowledge_base
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"]
ENTRYPOINT ["sh", "docker-entrypoint.sh"]
# One worker: rate limits live in memory, so a second process would count separately.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
