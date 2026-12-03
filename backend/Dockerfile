FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend

COPY pyproject.toml ./
COPY src ./src
RUN pip install ".[dev]"

COPY tests ./tests

RUN useradd --create-home --uid 1000 altara
USER altara

WORKDIR /app
EXPOSE 8000
CMD ["uvicorn", "altara.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
