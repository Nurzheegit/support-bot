#!/bin/sh
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
docker compose up -d --build --wait
echo
echo "Сайт с чатом:     http://localhost:${APP_PORT:-8000}"
echo "Панель оператора: http://localhost:${APP_PORT:-8000}/operator"
