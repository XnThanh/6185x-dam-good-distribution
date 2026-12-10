FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install dependencies first so Docker caches this layer between code changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY globals.py .
COPY tickets ./tickets
COPY tests ./tests
COPY workflows ./workflows

# Default command; docker-compose.yml overrides it per service (api / worker / migrate).
CMD ["uvicorn", "tickets.main:app", "--host", "0.0.0.0", "--port", "8000"]
