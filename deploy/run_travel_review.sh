#!/usr/bin/env bash
# Обёртка travel-review пушера. PATH с ~/.local/bin — иначе claude не найдётся
# (генерация дёргает мозг по подписке).
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd /opt/zavod/app || exit 1
exec /opt/zavod/venv/bin/python -m photo.review_push
