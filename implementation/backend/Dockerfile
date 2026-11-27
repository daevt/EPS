# One image serves the EPS backend and the simulated mock-providers service.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/backend

RUN groupadd --system eps && useradd --system --gid eps --home-dir /srv/backend eps \
    && mkdir -p /data/evidence && chown -R eps:eps /data

COPY pyproject.toml ./
COPY app ./app
COPY mock_providers ./mock_providers
RUN pip install --upgrade pip && pip install -e ".[dev]"

COPY alembic.ini ./
COPY alembic ./alembic
COPY tests ./tests
COPY docker-entrypoint.sh ./
RUN chmod +x docker-entrypoint.sh && chown -R eps:eps /srv/backend

USER eps
EXPOSE 8000 8100

ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["backend"]
