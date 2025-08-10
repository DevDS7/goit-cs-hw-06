# Використовуємо офіційний образ Python 3.12
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "poetry==2.1.4"

ENV POETRY_VIRTUALENVS_CREATE=false

COPY pyproject.toml poetry.lock ./

# Використовуємо нову команду sync, без застарілих прапорців і з виводом для діагностики
RUN poetry install --only main --no-interaction --no-ansi --no-root

COPY . .