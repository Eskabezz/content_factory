# План: деплой Дедуп-стража + Credit Meter + контрол-бота на VPS

Дата: 2026-06-15. Метод — как первый фото-порт: **tar + scp** (git/rsync на сервере НЕТ).
Эталон: `docs/superpowers/plans/2026-06-15-deploy-photo-factory-to-vps.md`.
Сервер: `ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213` (Cloudzy, 1 vCPU/2GB).
**Marzban/VPN/Caddy/Xray/vpn-* — НЕ трогать.**

## Что меняется
- Новые файлы: `photo/dedup.py`, `photo/credit_meter.py`, `photo/reports.py` (+ `photo/test_*.py`).
- Изменены: `photo/{store,flow,autopost,bot_photo,topics,textgen,selftest}.py`, `brain.py`, `config.json`,
  `requirements-photo.txt`.
- **Единственная новая pip-зависимость — `aiogram`** (нужна боту И импортится из `selftest.py`).
  Бэкенд-фичи новых зависимостей НЕ требуют (dedup на Pillow, остальное stdlib). Уже добавлен в `requirements-photo.txt`.
- Новые SQLite-таблицы `content_sigs`, `ai_calls` создаются **автоматически** через `store.init_db()`
  (CREATE TABLE IF NOT EXISTS) при старте autopost/бота. Ручной прогон НЕ нужен. Старые данные не трогаются.
- Новые ключи config (`claude_monthly_credit_usd`, `claude_credit_soft_stop`, `photo.dedup`) приедут в
  `/opt/zavod/app/config.json`. Если в секрет-конфиг не попадут — фичи берут безопасные дефолты
  (дедуп mode="warn" на встроенных порогах, кредит 0 = без лимита).

## Порядок (бот — в самую последнюю очередь)
1. **Стоп таймера** (избегаем гонки): `systemctl stop zavod-autopost.timer` (дождаться, если идёт `.service`).
2. **Бэкап**: `cp -a /opt/zavod/app /opt/zavod/app.bak-$(date +%Y%m%d-%H%M%S)` + `sudo -u zavod /opt/zavod/backup.sh`.
3. **Залить код** (tar с PC, exclude `__pycache__ *.pyc _backup_* *.bak*`; можно исключить `test_*.py`):
   пакуем `cfg.py brain.py gen_branding.py publish.py requirements-photo.txt config.json photo` →
   scp → `tar xzf … -C /opt/zavod/app && chown -R zavod:zavod /opt/zavod/app`.
   Проверить: появились `dedup.py credit_meter.py reports.py`.
4. **aiogram в venv**: `sudo -u zavod /opt/zavod/venv/bin/pip install aiogram`.
5. **Верификация ДО возврата таймера** (под `zavod`, `HOME=/var/lib/zavod`, cwd `/opt/zavod/app`):
   - `python -m photo.selftest` → ожидаем «N/N прошло» (вкл. dedup/credit_meter/импорт bot_photo).
   - таблицы: запросить `sqlite_master` → есть `ai_calls`, `content_sigs`.
   - `from photo import reports, credit_meter; reports.status_text(); credit_meter.status()` — без исключений.
   - сухой прогон: `sudo -u zavod /opt/zavod/run.sh dry` → генерация/рендер/QA + сводка, без ошибок.
6. **Вернуть таймер**: `systemctl start zavod-autopost.timer`.
7. **Поднять контрол-бот** (новый постоянный процесс):
   - ПРОВЕРИТЬ конфликт `getUpdates` на токене: `ps aux | grep -i bot`; `curl …/getWebhookInfo`
     (если webhook стоит — `deleteWebhook`). Рекомендация: завести ОТДЕЛЬНЫЙ `tg_photo_bot_token`.
   - `/opt/zavod/run_bot.sh` (heredoc, root, chmod 755): как `run.sh`, но `exec venv/bin/python -m photo.bot_photo`.
   - unit `/etc/systemd/system/zavod-bot.service`: `Type=simple`, `User=zavod`, `ExecStart=/opt/zavod/run_bot.sh`,
     `Restart=always`, `RestartSec=5`, та же песочница (NoNewPrivileges/ProtectSystem=strict/ProtectHome/
     ReadWritePaths=/var/lib/zavod/PrivateTmp), `MemoryMax=350M` (поднять до 500M при OOM), `CPUQuota=40%`,
     `Nice=10`, `OnFailure=zavod-alert@%n.service`.
   - `systemctl daemon-reload && systemctl enable --now zavod-bot.service`.
   - Проверка: `journalctl -u zavod-bot.service` → «[bot_photo] запущен», НЕТ `TelegramConflictError`;
     в Telegram от админа `/status`, `/cost`, `/digest` отвечают.

## Откат
- Код: стоп юнитов → `rm -rf /opt/zavod/app; mv /opt/zavod/app.bak-<ts> /opt/zavod/app; chown -R zavod:zavod`;
  вернуть таймер.
- Бот: `systemctl disable --now zavod-bot.service; rm …/zavod-bot.service /opt/zavod/run_bot.sh; daemon-reload`.
- Новые таблицы можно оставить (пустые, не мешают). БД — из `/var/lib/zavod/backups/` при повреждении.

## Риски
- Конфликт getUpdates на токене → `TelegramConflictError` (митигация: проверка + отдельный токен).
- aiogram не установлен → selftest и бот падают на импорте (шаг 4 обязателен).
- Двойной постинг: бот сам auto-каналы НЕ постит (review → очередь, публикация по кнопке/`/publish`); свериться
  с `mode` каналов перед стартом бота.
- Память 1 vCPU/2GB: не запускать `/gen` из бота во время autopost-окон; лимиты в юнитах + swap; OOM прибьёт наш процесс.
