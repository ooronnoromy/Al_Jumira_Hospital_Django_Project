FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
RUN DJANGO_ENV=development DJANGO_DEBUG=0 python manage.py collectstatic --noinput \
    && DJANGO_ENV=development DJANGO_DEBUG=0 python manage.py verify_static_assets
ENV DJANGO_ENV=production
CMD ["sh", "scripts/railway_start.sh"]
