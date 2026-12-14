FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/backend
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/constraints.txt ./
COPY backend/app ./app
COPY backend/scripts ./scripts
RUN pip install --no-cache-dir -c constraints.txt . && useradd --uid 10001 --create-home gre && mkdir -p /srv/data/documents /srv/data/governance /srv/backups && chown -R gre:gre /srv/data /srv/backups && chmod 700 /srv/data/documents /srv/data/governance /srv/backups
USER gre
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready',timeout=3)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
