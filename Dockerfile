# Dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# dependências do sistema (opcional, mas boas pra debug/certificados)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

# copia TODO o projeto (inclui templates/ e static/)
COPY . .

# as portas que vamos expor nos serviços
EXPOSE 8000 8001
