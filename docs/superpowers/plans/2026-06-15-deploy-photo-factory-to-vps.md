# Деплой фото-завода на VPS (A) — план реализации

> **Для исполнителя:** реализуется по `superpowers:executing-plans` (инлайн, с чекпойнтами) или
> `superpowers:subagent-driven-development`. Шаги — чекбоксы `- [ ]`. ⚠️ = меняет боевой сервер.

**Goal:** фото-завод генерирует и автопостит в TG/VK автономно на Cloudzy VPS, изолированно и
защищённо, с переносом существующей базы, ежедневными бэкапами и алертами; локальная Windows-задача
отключается (cutover).

**Architecture:** код — `/opt/zavod/app` (read-only в рантайме), venv — `/opt/zavod/venv`, всё
состояние и `$HOME` сервиса — `/var/lib/zavod` (секреты `~/.config/zavod`, данные `~/.local/share/zavod`,
Claude CLI и его конфиг `~/.local/bin` + `~/.claude`). Запуск — systemd-таймер (oneshot, песочница,
`User=zavod`, лимиты памяти/CPU). Мозг — нативный `claude` по OAuth-токену подписки.

**Tech stack:** Ubuntu 24.04, Python 3.12 + venv, systemd timer, Claude Code CLI (нативный установщик),
Pillow, requests, SQLite. SSH: `ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213`.

**Соглашения:**
- PC = эта Windows-машина (Bash/Git Bash). Корень проекта: `/c/Users/YOU/OneDrive/Документы/контент завод`.
- Локальные секреты PC: `C:\Users\YOU\AppData\Local\zavod\config.json` (есть vk_token, tg_bot_token, tg_admin_id, flux_api_key).
- ⚠️-шаги меняют сервер; перед ними — ничего необратимого без подтверждения.
- Реальные значения секретов (в т.ч. OAuth-токен) в этот документ НЕ пишем — подставляются при выполнении.

---

## Part A — правки кода под Linux (на PC, безопасно, обратимо)

### Task 1: Linux-фоллбэк шрифта в `gen_branding.font`

**Files:** Modify `app/gen_branding.py:15-22`

- [ ] **Step 1:** заменить тело `font()` — добавить пути DejaVu ПОСЛЕ виндовых имён (Windows не меняется):

```python
def font(size, bold=True):
    names = (["seguibl.ttf", "segoeuib.ttf", "arialbd.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
             if bold else
             ["segoeui.ttf", "arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    return ImageFont.load_default()
```

- [ ] **Step 2: проверка на PC.** Run: `cd "/c/Users/YOU/OneDrive/Документы/контент завод" && py -c "import sys; sys.path.insert(0,'app'); import gen_branding as g; f=g.font(60); print(type(f).__name__, getattr(f,'size',None))"`
  Expected: `FreeTypeFont 60` (на Windows подхватился виндовый шрифт — поведение не изменилось).

### Task 2: разделение путей в `cfg.py` (Linux XDG; Windows без изменений)

**Files:** Modify `app/cfg.py:8-18`

- [ ] **Step 1:** заменить блок от `HERE = ...` / `local_dir()` / `LOCAL_CONFIG = ...` на:

```python
HERE = os.path.dirname(os.path.abspath(__file__))
REPO_CONFIG = os.path.join(HERE, "config.json")


def _is_win():
    return os.name == "nt"


def config_dir():
    """Каталог СЕКРЕТОВ. Windows: %LOCALAPPDATA%\\zavod. Linux: $XDG_CONFIG_HOME/zavod (~/.config/zavod)."""
    if _is_win():
        base = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.environ.get("USERPROFILE", os.path.expanduser("~")), "AppData", "Local")
        return os.path.join(base, "zavod")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "zavod")


def data_dir():
    """Каталог ДАННЫХ (БД+медиа). Windows: как config_dir (единый %LOCALAPPDATA%\\zavod).
    Linux: $XDG_DATA_HOME/zavod (~/.local/share/zavod)."""
    if _is_win():
        return config_dir()
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "zavod")


def local_dir():
    """Обратная совместимость: store.py зовёт local_dir() ради каталога ДАННЫХ."""
    return data_dir()


LOCAL_CONFIG = os.path.join(config_dir(), "config.json")
```

- [ ] **Step 2: проверка на PC (поведение Windows не изменилось).** Run: `cd "/c/Users/YOU/OneDrive/Документы/контент завод" && py -c "import sys; sys.path.insert(0,'app'); import cfg; print(cfg.config_dir()); print(cfg.local_dir()); print(cfg.LOCAL_CONFIG)"`
  Expected: все три — под `C:\Users\YOU\AppData\Local\zavod` (как раньше). Существующие БД/секреты на PC не переезжают.

- [ ] **Step 3: проверка, что секреты PC всё ещё читаются.** Run: `cd "/c/Users/YOU/OneDrive/Документы/контент завод" && py -c "import sys; sys.path.insert(0,'app'); import cfg; c=cfg.load(); print('vk', bool(c.get('vk_token')), 'tg', bool(c.get('tg_bot_token')), 'flux', bool(c.get('flux_api_key')))"`
  Expected: `vk True tg True flux True`.

### Task 3: requirements-файл фото-завода

**Files:** Create `app/requirements-photo.txt`

- [ ] **Step 1:** создать файл с содержимым:

```
requests
Pillow
```

- [ ] **Step 2:** проверка: `cat "/c/Users/YOU/OneDrive/Документы/контент завод/app/requirements-photo.txt"` → две строки.

---

## Part B — база на сервере (⚠️ меняет сервер)

### Task 4: ⚠️ пользователь `zavod` + каталоги

- [ ] **Step 1:** создать системного пользователя с домашним каталогом `/var/lib/zavod` и каталог кода:
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'id zavod 2>/dev/null || useradd --system --create-home --home-dir /var/lib/zavod --shell /usr/sbin/nologin zavod; \
  mkdir -p /opt/zavod /var/lib/zavod/.config/zavod /var/lib/zavod/.local/share/zavod/photo /var/lib/zavod/backups; \
  chown -R zavod:zavod /var/lib/zavod; chmod 700 /var/lib/zavod/.config/zavod; echo OK'
```
  Expected: `OK`. Rollback: `userdel -r zavod; rm -rf /opt/zavod`.

- [ ] **Step 2: проверка:** `ssh ... root@... 'id zavod; ls -ld /opt/zavod /var/lib/zavod /var/lib/zavod/.config/zavod'`
  Expected: пользователь есть; каталоги принадлежат `zavod`; `.config/zavod` = `drwx------`.

### Task 5: ⚠️ Claude Code CLI (нативный, без Node), от `zavod`

- [ ] **Step 1:** установить CLI в дом `zavod` (`HOME=/var/lib/zavod` → бинарь в `/var/lib/zavod/.local/bin/claude`):
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'sudo -u zavod -H bash -lc "export HOME=/var/lib/zavod; curl -fsSL https://claude.ai/install.sh | bash -s stable"'
```
  Expected: установщик пишет путь `/var/lib/zavod/.local/bin/claude`.

- [ ] **Step 2:** отключить автообновление CLI:
```bash
ssh ... root@... 'sudo -u zavod bash -lc "mkdir -p /var/lib/zavod/.claude && printf %s \"{\\\"env\\\":{\\\"DISABLE_AUTOUPDATER\\\":\\\"1\\\"}}\" > /var/lib/zavod/.claude/settings.json"'
```

- [ ] **Step 3: проверка:** `ssh ... root@... 'sudo -u zavod env HOME=/var/lib/zavod /var/lib/zavod/.local/bin/claude --version'`
  Expected: печатает версию (напр. `2.x.x`). Если ошибка — зафиксировать и не идти дальше.

### Task 6: ⚠️ копирование кода на сервер

- [ ] **Step 1 (на PC):** упаковать только нужное (без мусора) и залить:
```bash
PROJ="/c/Users/YOU/OneDrive/Документы/контент завод"
tar -C "$PROJ/app" \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='_backup_*' --exclude='*.bak' --exclude='*.bak_*' \
  -czf /tmp/zavod_app.tgz cfg.py brain.py gen_branding.py publish.py requirements-photo.txt config.json photo
scp -i C:/Users/YOU/.ssh/id_ed25519 /tmp/zavod_app.tgz root@107.189.20.213:/tmp/zavod_app.tgz
```
- [ ] **Step 2 (сервер):** распаковать и отдать `zavod`:
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'mkdir -p /opt/zavod/app && tar xzf /tmp/zavod_app.tgz -C /opt/zavod/app && chown -R zavod:zavod /opt/zavod && rm -f /tmp/zavod_app.tgz && ls /opt/zavod/app'
```
  Expected: список содержит `cfg.py brain.py gen_branding.py publish.py config.json photo requirements-photo.txt`.
- [ ] **Step 3: проверка наличия маскота:** `ssh ... root@... 'ls -l /opt/zavod/app/photo/branding/ded_petr_ref.png'`
  Expected: файл есть (нужен для дефолтного пути маскота).

### Task 7: ⚠️ venv + зависимости

- [ ] **Step 1:**
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'sudo -u zavod bash -lc "python3 -m venv /opt/zavod/venv && /opt/zavod/venv/bin/pip -q install --upgrade pip && /opt/zavod/venv/bin/pip -q install -r /opt/zavod/app/requirements-photo.txt && /opt/zavod/venv/bin/pip list | grep -iE \"pillow|requests\""'
```
  Expected: строки `Pillow x.y` и `requests x.y`.
- [ ] **Step 2: проверка импортов** (с правильным HOME/cwd):
```bash
ssh ... root@... 'cd /opt/zavod/app && sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "import cfg, brain, gen_branding; from photo import flow, store, budget, textgen, imagegen, qa; print(\"imports ok\"); print(\"data_dir\", cfg.data_dir(), \"config_dir\", cfg.config_dir())"'
```
  Expected: `imports ok`; `data_dir /var/lib/zavod/.local/share/zavod`, `config_dir /var/lib/zavod/.config/zavod`.

### Task 8: ⚠️ секреты на сервере (значения не пишем в план)

**Подход:** копируем СУЩЕСТВУЮЩИЙ локальный секрет-конфиг PC (там уже vk/tg/flux-токены, проверенные в бою),
затем добавляем `claude_oauth_token` (из чата) и `mascot_ref=""`.

- [ ] **Step 1 (на PC):** залить локальный секрет-конфиг во временный файл сервера:
```bash
scp -i C:/Users/YOU/.ssh/id_ed25519 "/c/Users/YOU/AppData/Local/zavod/config.json" root@107.189.20.213:/tmp/zavod_secrets.json
```
- [ ] **Step 2 (сервер):** положить на место, выставить токен и `mascot_ref`, права `600`, владелец `zavod`.
  При выполнении `OAUTH_TOKEN` подставляется из чата (в документ-план не пишем):
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'install -o zavod -g zavod -m 600 /tmp/zavod_secrets.json /var/lib/zavod/.config/zavod/config.json && rm -f /tmp/zavod_secrets.json && \
  sudo -u zavod env HOME=/var/lib/zavod OAUTH="<OAUTH_TOKEN_ИЗ_ЧАТА>" /opt/zavod/venv/bin/python - <<PY
import json,os
p="/var/lib/zavod/.config/zavod/config.json"
d=json.load(open(p,encoding="utf-8-sig"))
d["claude_oauth_token"]=os.environ["OAUTH"]
d["mascot_ref"]=""          # пусто -> flow.py возьмёт дефолт photo/branding/ded_petr_ref.png
d.setdefault("model","claude-sonnet-4-6")
json.dump(d,open(p,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
print("secrets keys:", [k for k,v in d.items() if isinstance(v,str) and v.strip()])
PY'
```
  Expected: список ключей содержит `vk_token, tg_bot_token, tg_admin_id, flux_api_key, claude_oauth_token`.
- [ ] **Step 3: проверка прав:** `ssh ... root@... 'ls -l /var/lib/zavod/.config/zavod/config.json'`
  Expected: `-rw------- 1 zavod zavod`.

### Task 9: ⚠️ перенос базы и медиа с PC

> Делать ПОСЛЕ остановки локального автопостинга желательно, но т.к. cutover ещё впереди —
> копируем сейчас «как есть» (включая WAL), а финальную свежую копию повторим на шаге cutover (Task 13).

- [ ] **Step 1 (на PC):** залить БД (+ WAL/SHM, если есть) и медиа:
```bash
LD="/c/Users/YOU/AppData/Local/zavod/photo"
scp -i C:/Users/YOU/.ssh/id_ed25519 "$LD/photo.db" root@107.189.20.213:/tmp/photo.db
for f in photo.db-wal photo.db-shm; do [ -f "$LD/$f" ] && scp -i C:/Users/YOU/.ssh/id_ed25519 "$LD/$f" root@107.189.20.213:/tmp/$f; done
# медиа (может быть много; если большое — пропустить, картинки перегенерятся):
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'mkdir -p /var/lib/zavod/.local/share/zavod/photo/media'
scp -i C:/Users/YOU/.ssh/id_ed25519 -r "$LD/media/." root@107.189.20.213:/var/lib/zavod/.local/share/zavod/photo/media/ 2>/dev/null || echo "media skip/empty"
```
- [ ] **Step 2 (сервер):** разложить БД и выставить владельца:
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'mv /tmp/photo.db* /var/lib/zavod/.local/share/zavod/photo/ 2>/dev/null; chown -R zavod:zavod /var/lib/zavod/.local/share/zavod; echo moved'
```
- [ ] **Step 3: проверка целостности БД:**
```bash
ssh ... root@... 'cd /opt/zavod/app && sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "from photo import store; print(\"posted:\", store.count_by_status(\"posted\")); print(store.list_posts(limit=1)[:1] and \"db ok\")"'
```
  Expected: `posted: <число>` (совпадает с PC), `db ok`.

---

## Part C — сервис, расписание, мозг (⚠️)

### Task 10: ⚠️ wrapper-скрипт запуска (единое окружение для сервиса и ручных прогонов)

**Files:** Create на сервере `/opt/zavod/run.sh`

- [ ] **Step 1:**
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'cat > /opt/zavod/run.sh <<"SH"
#!/bin/bash
export HOME=/var/lib/zavod
export PATH=/var/lib/zavod/.local/bin:/usr/local/bin:/usr/bin:/bin
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
cd /opt/zavod/app || exit 1
exec /opt/zavod/venv/bin/python -m photo.autopost "$@"
SH
chmod 755 /opt/zavod/run.sh; chown root:zavod /opt/zavod/run.sh; echo OK'
```
  Expected: `OK`.

### Task 11: ⚠️ проверка мозга headless (до постинга)

- [ ] **Step 1: статус аутентификации claude** (должна быть подписка, не API):
```bash
ssh ... root@... 'sudo -u zavod env HOME=/var/lib/zavod CLAUDE_CODE_OAUTH_TOKEN=$(sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "import sys;sys.path.insert(0,\"/opt/zavod/app\");import cfg;print(cfg.oauth_token())") /var/lib/zavod/.local/bin/claude /status 2>&1 | head -20'
```
  Expected: видно, что активна подписка/OAuth (не «API key»). Если требует онбординг — выполнить Task 11b.
- [ ] **Step 1b (если нужно): предзаполнить онбординг** `~/.claude.json`:
```bash
ssh ... root@... 'sudo -u zavod bash -lc "printf %s \"{\\\"hasCompletedOnboarding\\\":true}\" > /var/lib/zavod/.claude.json"'
```
- [ ] **Step 2: реальный тест мозга через brain.ask_claude:**
```bash
ssh ... root@... 'cd /opt/zavod/app && sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "import brain; print(brain.ask_claude(\"Ответь одним словом: тест\", model=\"claude-sonnet-4-6\")[:120])"'
```
  Expected: непустой ответ от модели. Если падает — чинить (PATH/токен/онбординг) ДО постинга.

### Task 12: ⚠️ systemd сервис + таймер

**Files:** Create `/etc/systemd/system/zavod-autopost.service`, `/etc/systemd/system/zavod-autopost.timer`

- [ ] **Step 1: сервис (oneshot, песочница):**
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'cat > /etc/systemd/system/zavod-autopost.service <<"UNIT"
[Unit]
Description=Zavod photo autopost (one slice)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=zavod
Group=zavod
ExecStart=/opt/zavod/run.sh
UnsetEnvironment=ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/zavod
PrivateTmp=yes
MemoryMax=750M
CPUQuota=80%
Nice=10
OnFailure=zavod-alert@%n.service
UNIT
echo OK'
```
- [ ] **Step 2: таймер (≈10:00–20:00 МСК, 5 срезов в день → 5 постов/канал):**
```bash
ssh ... root@... 'cat > /etc/systemd/system/zavod-autopost.timer <<"UNIT"
[Unit]
Description=Zavod photo autopost schedule

[Timer]
OnCalendar=*-*-* 10:00 Europe/Moscow
OnCalendar=*-*-* 12:30 Europe/Moscow
OnCalendar=*-*-* 15:00 Europe/Moscow
OnCalendar=*-*-* 17:30 Europe/Moscow
OnCalendar=*-*-* 20:00 Europe/Moscow
Persistent=false

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload; echo OK'
```
  Expected: `OK`. (Таймер пока НЕ включаем — сначала ручные прогоны, Task 13-14.)

---

## Part D — проверка и cutover (⚠️)

### Task 13: ⚠️ сухой прогон (без боевого постинга)

> `dry`: VK не постит, TG уходит в личку админу. Сначала освежим базу (локальный завод за день мог
> добавить посты): повторить Task 9 Step 1-2 если с момента копирования прошло время.

- [ ] **Step 1:** `ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'sudo -u zavod /opt/zavod/run.sh dry 2>&1 | tail -40'`
  Expected: в выводе видно `[flow] ... тема=`, генерацию текста, рендер карточки, QA, и сводку. Карточка
  создаётся в `/var/lib/zavod/.local/share/zavod/photo/media`. Ошибок нет.
- [ ] **Step 2: глянуть карточку** (скачать на PC и открыть глазами — читаемый ли текст/шрифт):
```bash
ssh ... root@... 'ls -t /var/lib/zavod/.local/share/zavod/photo/media/*_card.png | head -1'
scp -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213:"<путь_из_прошлой_команды>" /tmp/card_check.png
```
  Expected: на карточке текст крупный и читаемый (DejaVu сработал, не `load_default`).

### Task 14: ⚠️ боевой одиночный прогон

- [ ] **Step 1:** `ssh ... root@... 'sudo -u zavod /opt/zavod/run.sh 2>&1 | tail -40'`
  Expected: сводка `📦 Автопостинг: выложено N, ошибок 0`; в выводе ссылки на посты TG/VK.
- [ ] **Step 2: проверить вживую** — открыть появившиеся ссылки `t.me/...` и `vk.com/wall...` (есть в выводе). Картинка и текст на месте.

### Task 15: ⚠️ cutover — включить таймер на сервере, выключить локальную задачу на PC

- [ ] **Step 1: финальный свежий перенос базы** (чтобы дедуп/счётчики совпали): повторить Task 9 Step 1-2.
- [ ] **Step 2: включить таймер:** `ssh ... root@... 'systemctl enable --now zavod-autopost.timer && systemctl list-timers zavod-autopost.timer --no-pager'`
  Expected: таймер активен, виден `NEXT`.
- [ ] **Step 3 (на PC): отключить локальный автопостинг** (иначе двойной постинг/расход):
  Run (PowerShell): `schtasks /Change /TN ZavodPhotoAutopost /DISABLE`
  Expected: `SUCCESS`. Проверка: `schtasks /Query /TN ZavodPhotoAutopost /FO LIST | findstr Status` → `Disabled`.

---

## Part E — защита: бэкапы и алерты (⚠️)

### Task 16: ⚠️ ежедневный бэкап на сервере (ротация 7)

**Files:** Create `/opt/zavod/backup.sh`, `/etc/systemd/system/zavod-backup.service` + `.timer`

- [ ] **Step 1: скрипт бэкапа** (БД+секреты+медиа, + алерт при <5 ГБ диска):
```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'cat > /opt/zavod/backup.sh <<"SH"
#!/bin/bash
set -e
D=/var/lib/zavod/backups
TS=$(date +%Y%m%d-%H%M%S)
tar czf "$D/zavod-$TS.tgz" -C /var/lib/zavod .config/zavod .local/share/zavod 2>/dev/null || true
ls -1t "$D"/zavod-*.tgz | tail -n +8 | xargs -r rm -f
FREEKB=$(df --output=avail -k /var/lib/zavod | tail -1)
if [ "$FREEKB" -lt 5242880 ]; then
  /opt/zavod/venv/bin/python -c "import sys;sys.path.insert(0,\"/opt/zavod/app\");import cfg,requests;c=cfg.load();t=c.get(\"tg_bot_token\");a=c.get(\"tg_admin_id\");requests.post(f\"https://api.telegram.org/bot{t}/sendMessage\",data={\"chat_id\":a,\"text\":\"⚠️ zavod: мало места на диске (<5GB)\"},timeout=20)" || true
fi
SH
chmod 755 /opt/zavod/backup.sh; chown root:zavod /opt/zavod/backup.sh; echo OK'
```
- [ ] **Step 2: сервис+таймер бэкапа (ежедневно 04:00 МСК):**
```bash
ssh ... root@... 'cat > /etc/systemd/system/zavod-backup.service <<"UNIT"
[Unit]
Description=Zavod daily backup
[Service]
Type=oneshot
User=zavod
ExecStart=/opt/zavod/backup.sh
ReadWritePaths=/var/lib/zavod
UNIT
cat > /etc/systemd/system/zavod-backup.timer <<"UNIT"
[Unit]
Description=Zavod backup schedule
[Timer]
OnCalendar=*-*-* 04:00 Europe/Moscow
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload && systemctl enable --now zavod-backup.timer && echo OK'
```
- [ ] **Step 3: проверка — прогнать бэкап вручную:** `ssh ... root@... 'sudo -u zavod /opt/zavod/backup.sh && ls -lh /var/lib/zavod/backups'`
  Expected: появился `zavod-<ts>.tgz`.

### Task 17: ⚠️ алерт при падении автопостинга (systemd OnFailure)

**Files:** Create `/opt/zavod/alert.sh`, `/etc/systemd/system/zavod-alert@.service`

- [ ] **Step 1: скрипт алерта** (шлёт в TG админу):
```bash
ssh ... root@... 'cat > /opt/zavod/alert.sh <<"SH"
#!/bin/bash
UNIT="$1"
/opt/zavod/venv/bin/python -c "import sys;sys.path.insert(0,\"/opt/zavod/app\");import cfg,requests;c=cfg.load();t=c.get(\"tg_bot_token\");a=c.get(\"tg_admin_id\");requests.post(f\"https://api.telegram.org/bot{t}/sendMessage\",data={\"chat_id\":a,\"text\":\"❌ zavod: упал юнит $UNIT (см. journalctl -u $UNIT)\"},timeout=20)" || true
SH
chmod 755 /opt/zavod/alert.sh; chown root:zavod /opt/zavod/alert.sh
cat > /etc/systemd/system/zavod-alert@.service <<"UNIT"
[Unit]
Description=Zavod failure alert for %i
[Service]
Type=oneshot
User=zavod
ExecStart=/opt/zavod/alert.sh %i
UNIT
systemctl daemon-reload; echo OK'
```
- [ ] **Step 2: проверка** — сэмулировать падение: `ssh ... root@... 'systemctl start zavod-alert@test.service; journalctl -u zavod-alert@test.service --no-pager | tail -5'` и проверить, что в TG пришло сообщение.

### Task 18: ⚠️ офф-сервер бэкап критичного (на PC, по расписанию)

**Files:** Create на PC `C:\Users\YOU\zavod\pull_backup.ps1` + задача планировщика

- [ ] **Step 1: скрипт на PC** — тянет свежий бэкап с сервера (только критичное: архив уже без тяжёлого
  медиа? нет — серверный бэкап включает медиа; для оффсайта берём ТОЛЬКО БД+секреты отдельно):
```powershell
$key="C:\Users\YOU\.ssh\id_ed25519"
$dst="C:\Users\YOU\zavod\offsite"; New-Item -ItemType Directory -Force $dst | Out-Null
$ts=Get-Date -Format "yyyyMMdd-HHmmss"
& scp -i $key root@107.189.20.213:/var/lib/zavod/.config/zavod/config.json "$dst\config-$ts.json"
& scp -i $key root@107.189.20.213:/var/lib/zavod/.local/share/zavod/photo/photo.db "$dst\photo-$ts.db"
Get-ChildItem "$dst\photo-*.db" | Sort-Object LastWriteTime -Desc | Select-Object -Skip 14 | Remove-Item -Force
Get-ChildItem "$dst\config-*.json" | Sort-Object LastWriteTime -Desc | Select-Object -Skip 14 | Remove-Item -Force
```
- [ ] **Step 2: задача планировщика на PC** (ежедневно, при включённом ПК):
  Run (PowerShell): `schtasks /Create /TN ZavodOffsiteBackup /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\YOU\zavod\pull_backup.ps1" /SC DAILY /ST 21:00 /F`
  Expected: `SUCCESS`. Проверка: запустить вручную `schtasks /Run /TN ZavodOffsiteBackup` → в `offsite\` появились свежие `config-*.json` и `photo-*.db`.

---

## Self-review заметки
- Покрытие спека: пользователь/песочница (T4,T12), Claude CLI без Node (T5), код+deps (T1-3,T6-7),
  секреты 600 + нет API-ключа (T8,T10,T12), миграция БД (T9,T15), таймер 10:00–20:00 (T12), cutover (T15),
  бэкап локальный+оффсайт (T16,T18), алерты сбой+диск (T16,T17). SSH-харднинг — уже сделан (в спеке).
- ⚠️ Перед Part B (первое изменение сервера) — явная пауза на подтверждение.
- Откат: всё наше — в `zavod`/`/opt/zavod`/`/var/lib/zavod` + 4 systemd-юнита; удаляется без следов
  для Marzban (`systemctl disable --now zavod-*.timer; rm юниты; userdel -r zavod; rm -rf /opt/zavod`).
```
