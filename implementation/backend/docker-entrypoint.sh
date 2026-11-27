#!/bin/sh
# Usage: docker-entrypoint.sh [backend|mock-providers|<any command>]
set -e

case "$1" in
  backend)
    # Migrations always run before the API starts (plan.md §7.3 step 5).
    alembic upgrade head
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
    ;;
  mock-providers)
    exec uvicorn mock_providers.main:app --host 0.0.0.0 --port 8100
    ;;
  *)
    exec "$@"
    ;;
esac
