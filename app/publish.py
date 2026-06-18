# publish.py — автопубликация готовых роликов на площадки.
# Сейчас: VK Клипы + YouTube Shorts. Telegram добавим позже.
# Токены/доступы — в config.json рядом (в чат НЕ вставляем).
#
# Готовые ролики кладёт pipeline.py: ...\Завод_готовое\<видео>\ролик_*.mp4
#
# Команды:
#   python publish.py config                       — показать, что настроено
#   python publish.py vk-check                      — проверить VK-токен (ничего не постит)
#   python publish.py yt-auth                       — разовый вход в Google (откроет браузер)
#   python publish.py one  vk|yt <папка> [draft]    — залить ОДИН неопубликованный ролик
#   python publish.py folder vk|yt <папка>          — залить ВСЕ неопубликованные ролики
#   (draft = тихо/приватно, без поста на стену и без публичности — для проверки)

import os, sys, re, json, glob, time, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")

# ---------- конфиг ----------
def load_config():
    # секреты — вне OneDrive (%LOCALAPPDATA%\zavod\config.json), сливаем через cfg.load()
    try:
        import cfg
        return cfg.load()
    except Exception:
        pass
    if os.path.exists(CONFIG):
        try:
            return json.load(open(CONFIG, encoding="utf-8-sig"))
        except Exception:
            pass
    return {}

def _need(cfg, key, hint):
    v = cfg.get(key) or os.environ.get(key.upper())
    if not v:
        raise RuntimeError(f"Нет {key}. {hint}")
    return v

# ---------- учёт опубликованного (чтобы не дублировать) ----------
def _posted_path(folder):
    return os.path.join(folder, "_posted.json")

def _load_posted(folder):
    p = _posted_path(folder)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8-sig"))
        except Exception:
            pass
    return {}

def _mark_posted(folder, fname, platform, info):
    data = _load_posted(folder)
    data.setdefault(fname, {})[platform] = {"ts": int(time.time()), "info": info}
    json.dump(data, open(_posted_path(folder), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ---------- заголовок / описание / теги ----------
def _auto_tags(source_title):
    base = ["нарезки", "юмор", "shorts", "рек", "смешное"]
    words = re.findall(r"[0-9A-Za-zА-Яа-яЁё]{4,}", source_title or "")[:3]
    return base + [w.lower() for w in words]

def _caption_for(folder, fname, cfg):
    """(title, description, tags). hook/description/tags берём из selected.json (их даёт Claude);
    если их нет — заголовок из хука/названия, теги авто."""
    hook, desc_txt, tags = None, "", []
    sj = os.path.join(folder, "selected.json")
    if os.path.exists(sj):
        try:
            for m in json.load(open(sj, encoding="utf-8-sig")):
                if m.get("id") and m["id"] in fname:
                    hook = m.get("hook"); desc_txt = m.get("description") or ""
                    tags = m.get("tags") or []; break
        except Exception:
            pass
    title = hook or os.path.basename(folder)
    if not tags:
        tags = _auto_tags(os.path.basename(folder))
    cta = cfg.get("cta", "")
    hashtags = " ".join("#" + re.sub(r"[^0-9A-Za-zА-Яа-яЁё_]", "", t) for t in tags if t)
    description = "\n\n".join(x for x in [desc_txt or hook, cta, hashtags] if x).strip()
    return title[:128], description, tags

# ---------- VK ----------
VK_API = "https://api.vk.com/method/"
VK_V = "5.199"

def _vk_call(method, token, **params):
    import requests
    params["access_token"] = token; params["v"] = VK_V
    r = requests.post(VK_API + method, data=params, timeout=60).json()
    if "error" in r:
        e = r["error"]
        raise RuntimeError(f"VK {method}: [{e.get('error_code')}] {e.get('error_msg')}")
    return r["response"]

def _vk_group_id_from_token(token):
    resp = _vk_call("groups.getById", token)
    groups = resp.get("groups") if isinstance(resp, dict) else resp
    if groups:
        return str(groups[0]["id"])
    raise RuntimeError("Не смог определить id сообщества из токена — добавь vk_group_id вручную.")

def publish_vk(video_path, title, description, tags=None, cfg=None, draft=False):
    """Заливает вертикальное видео в сообщество VK. draft=True — тихо в «Видео» без поста на стену;
    draft=False — публикует на стену (попадает в Клипы). Нужен ПОЛЬЗОВАТЕЛЬСКИЙ токен (video,wall,groups)."""
    import requests
    cfg = cfg or load_config()
    token = _need(cfg, "vk_token", "Пользовательский токен VK (scope: video,wall,groups,offline) в config.json.")
    group_id = str(cfg.get("vk_group_id") or os.environ.get("VK_GROUP_ID") or "").lstrip("-")
    if not group_id:
        group_id = _vk_group_id_from_token(token)
    save = _vk_call("video.save", token, name=title[:128], description=(description or "")[:1000],
                    group_id=group_id, wallpost=(0 if draft else 1))
    upload_url = save["upload_url"]
    with open(video_path, "rb") as f:
        requests.post(upload_url, files={"video_file": f}, timeout=600)
    owner = save.get("owner_id", "-" + group_id); vid = save.get("video_id")
    return {"link": f"https://vk.com/video{owner}_{vid}" if vid else "(загружено)"}

# ---------- YouTube ----------
YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
YT_TOKEN = os.path.join(HERE, "yt_token.json")

def _yt_service(cfg=None):
    cfg = cfg or load_config()
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        raise RuntimeError("Нет библиотек Google. Установи:\n"
                           "  pip install google-api-python-client google-auth-oauthlib")
    creds = None
    if os.path.exists(YT_TOKEN):
        creds = Credentials.from_authorized_user_file(YT_TOKEN, YT_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            secret = cfg.get("yt_client_secret") or os.path.join(HERE, "client_secret.json")
            if not os.path.exists(secret):
                raise RuntimeError("Нет client_secret.json. Скачай OAuth-файл (Desktop) из Google Cloud "
                                   "и положи рядом как client_secret.json (или путь в yt_client_secret).")
            creds = InstalledAppFlow.from_client_secrets_file(secret, YT_SCOPES).run_local_server(port=0)
        open(YT_TOKEN, "w").write(creds.to_json())
    return build("youtube", "v3", credentials=creds)

def publish_youtube(video_path, title, description, tags=None, cfg=None, draft=False):
    """Заливает вертикальный ролик как YouTube Shorts. draft=True → privacy=private (только ты)."""
    from googleapiclient.http import MediaFileUpload
    yt = _yt_service(cfg)
    desc = (description or "").strip()
    if "#Shorts" not in desc:
        desc = (desc + "\n\n#Shorts").strip()
    body = {"snippet": {"title": (title or "Видео")[:100], "description": desc[:4900],
                        "tags": (tags or [])[:15], "categoryId": "24"},
            "status": {"privacyStatus": "private" if draft else "public",
                       "selfDeclaredMadeForKids": False}}
    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    resp = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    return {"link": f"https://youtube.com/shorts/{resp['id']}"}

# ---------- Telegram (канал-воронка) ----------
def _tg_chat(raw):
    """Приводит канал к chat_id: 'https://t.me/narezkivid' / 'narezkivid' -> '@narezkivid'."""
    s = (raw or "").strip()
    if s.startswith("http"):
        s = s.rstrip("/").split("/")[-1]
    if s and not s.startswith("@") and not s.lstrip("-").isdigit():
        s = "@" + s
    return s

def publish_telegram(video_path, title, description, tags=None, cfg=None, draft=False):
    """Отправляет ролик в Telegram-канал через Bot API. Бот должен быть АДМИНОМ канала."""
    import requests
    cfg = cfg or load_config()
    token = _need(cfg, "tg_bot_token", "Создай бота у @BotFather, токен в config.json (tg_bot_token).")
    chat = _tg_chat(_need(cfg, "tg_channel", "Укажи канал в config.json (tg_channel) и сделай бота админом."))
    if (description or "").startswith(title or "\0"):
        caption = description
    else:
        caption = "\n\n".join(x for x in [title, description] if x)
    caption = (caption or "").strip()[:1024]
    with open(video_path, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendVideo",
                          data={"chat_id": chat, "caption": caption, "supports_streaming": True},
                          files={"video": f}, timeout=600).json()
    if not r.get("ok"):
        raise RuntimeError(f"Telegram: {r.get('description')}")
    mid = r["result"]["message_id"]
    return {"link": f"https://t.me/{str(chat).lstrip('@')}/{mid}"}

# ---------- общий слой ----------
PLATFORMS = {"vk": publish_vk, "yt": publish_youtube, "tg": publish_telegram}

def _finals(folder):
    return sorted(p for p in glob.glob(os.path.join(folder, "*.mp4"))
                  if "_shorts" not in os.path.basename(p))

def publish_one(folder, platform, draft=False, cfg=None):
    cfg = cfg or load_config()
    posted = _load_posted(folder)
    pick = next((p for p in _finals(folder)
                 if not posted.get(os.path.basename(p), {}).get(platform)), None)
    if not pick:
        print("Нет неопубликованных роликов в папке."); return None
    fname = os.path.basename(pick)
    title, desc, tags = _caption_for(folder, fname, cfg)
    print(f"{platform.upper()}{' (черновик)' if draft else ''} ← {fname}", flush=True)
    print(f"  title: {title}\n  tags:  {tags}", flush=True)
    res = PLATFORMS[platform](pick, title, desc, tags, cfg, draft=draft)
    if not draft:
        _mark_posted(folder, fname, platform, res.get("link"))
    print("  ->", res.get("link"))
    return res

def publish_clip(folder, fname, platform, draft=False, cfg=None):
    """Опубликовать КОНКРЕТНЫЙ ролик на площадку (для кнопки в окне)."""
    cfg = cfg or load_config()
    title, desc, tags = _caption_for(folder, fname, cfg)
    res = PLATFORMS[platform](os.path.join(folder, fname), title, desc, tags, cfg, draft=draft)
    if not draft:
        _mark_posted(folder, fname, platform, res.get("link"))
    return res

def publish_folder(folder, platform, cfg=None):
    cfg = cfg or load_config()
    posted = _load_posted(folder); done, skipped = [], []
    for p in _finals(folder):
        fname = os.path.basename(p)
        if posted.get(fname, {}).get(platform):
            skipped.append(fname); continue
        title, desc, tags = _caption_for(folder, fname, cfg)
        print(f"{platform.upper()} ← {fname} ...", flush=True)
        res = PLATFORMS[platform](p, title, desc, tags, cfg, draft=False)
        _mark_posted(folder, fname, platform, res.get("link"))
        print("   ок:", res.get("link")); done.append(fname)
    return done, skipped

# ---------- ручной режим (YouTube/TikTok/Instagram: API закрыт аудитом/гео) ----------
UPLOAD_URLS = {
    "yt": "https://www.youtube.com/upload",
    "tt": "https://www.tiktok.com/tiktokstudio/upload",
    "ig": "https://www.instagram.com/",
}
PLATFORM_NAMES = {"vk": "VK", "yt": "YouTube", "tt": "TikTok", "ig": "Instagram", "tg": "Telegram"}

def out_dir():
    home = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    return os.path.join(home, "Videos", "Завод_готовое")

def list_folders():
    """Папки с готовыми роликами (свежие сверху)."""
    root = out_dir()
    if not os.path.isdir(root):
        return []
    dirs = [d for d in glob.glob(os.path.join(root, "*")) if os.path.isdir(d) and _finals(d)]
    return sorted(dirs, key=os.path.getmtime, reverse=True)

def clip_status(folder):
    """[(имя_файла, {vk,yt,tt,ig: уже выложен?}), ...]"""
    posted = _load_posted(folder)
    res = []
    for p in _finals(folder):
        fn = os.path.basename(p)
        st = posted.get(fn, {})
        res.append((fn, {k: bool(st.get(k)) for k in ("vk", "yt", "tt", "ig")}))
    return res

def reveal_in_explorer(path):
    """Открыть проводник с выделенным файлом — чтобы перетащить в браузер."""
    try:
        subprocess.run(["explorer", "/select,", os.path.normpath(path)])
    except Exception:
        pass

def open_upload_pages(platforms):
    """Открыть страницы загрузки выбранных сервисов в браузере (в залогиненном аккаунте)."""
    import webbrowser
    for p in platforms:
        if UPLOAD_URLS.get(p):
            webbrowser.open(UPLOAD_URLS[p])

def mark_manual(folder, fname, platform, link="(вручную)"):
    _mark_posted(folder, fname, platform, link)

# ---------- CLI ----------
def main():
    a = sys.argv
    if len(a) < 2:
        print(__doc__ or "config | vk-check | yt-auth | one | folder"); return
    cmd = a[1]
    if cmd == "config":
        cfg = load_config()
        for k in ["vk_token", "vk_group_id", "yt_client_secret", "tg_bot_token", "tg_channel", "cta"]:
            v = cfg.get(k)
            shown = ("…" + str(v)[-4:]) if (v and "token" in k) else (v if v else "— не задано")
            print(f"  {k}: {shown}")
        print(f"\nфайл: {CONFIG}")
    elif cmd == "vk-check":
        cfg = load_config()
        token = _need(cfg, "vk_token", "Добавь vk_token в config.json")
        gid = str(cfg.get("vk_group_id") or "").lstrip("-")
        resp = _vk_call("groups.getById", token, group_ids=gid) if gid else _vk_call("groups.getById", token)
        groups = resp.get("groups") if isinstance(resp, dict) else resp
        g = groups[0]
        print(f"Токен рабочий ✔  Сообщество: «{g.get('name')}»  id={g.get('id')}  "
              f"https://vk.com/club{g.get('id')}")
    elif cmd == "yt-auth":
        _yt_service()
        print("Google подключён ✔  (yt_token.json сохранён)")
    elif cmd == "one":
        platform, folder = a[2], a[3]
        draft = (len(a) > 4 and a[4] == "draft")
        publish_one(folder, platform, draft=draft)
    elif cmd == "folder":
        platform, folder = a[2], a[3]
        done, skipped = publish_folder(folder, platform)
        print(f"\nГотово. Залито: {len(done)}, пропущено (уже было): {len(skipped)}")
    else:
        print("Команды: config | vk-check | yt-auth | one <vk|yt> <папка> [draft] | folder <vk|yt> <папка>")

if __name__ == "__main__":
    main()
