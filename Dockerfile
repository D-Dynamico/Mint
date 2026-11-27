# Backup host: Hugging Face Space (Docker), WORKFLOWS.md Stage 4.
# Spaces expect port 7860 and a non-root user with uid 1000.
# Secrets go in the Space settings, never in this image.
FROM python:3.12.10-slim

RUN useradd --create-home --uid 1000 app
WORKDIR /home/app/mint

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

USER app
ENV PORT=7860
EXPOSE 7860
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
