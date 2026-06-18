# app.py — веб-пульт завода (FastAPI). Вход по паролю, CRUD каналов и ниш.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import cfg
from control import store, ping

HERE = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

PASSWORD = os.environ.get("ZAVOD_CONTROL_PASSWORD", "")
SECRET = os.environ.get("ZAVOD_CONTROL_SECRET", "change-me-please")

app = FastAPI(title="Пульт завода")
app.add_middleware(SessionMiddleware, secret_key=SECRET, max_age=14 * 24 * 3600)


def _authed(request):
    return bool(request.session.get("ok"))


def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- вход/выход
@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request, error: str = ""):
    return templates.TemplateResponse("login.html", {"request": request, "error": error})


@app.post("/login", response_class=HTMLResponse)
def login(request: Request, password: str = Form("")):
    if PASSWORD and password == PASSWORD:
        request.session["ok"] = True
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "login.html", {"request": request, "error": "Неверный пароль"})


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=302)


# ---------------------------------------------------------------- дашборд
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    channels = cfg.load_channels() or []
    niches = cfg.load_niches() or []
    return templates.TemplateResponse(
        "index.html", {"request": request, "channels": channels, "niches": niches})


# ---------------------------------------------------------------- каналы
@app.get("/channels/new", response_class=HTMLResponse)
@app.get("/channels/edit/{name}", response_class=HTMLResponse)
def channel_form(request: Request, name: str = ""):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    ch = {}
    if name:
        for c in (cfg.load_channels() or []):
            if c.get("name") == name:
                ch = c
                break
    niches = cfg.load_niches() or []
    return templates.TemplateResponse(
        "channel_form.html", {"request": request, "ch": ch, "niches": niches, "error": ""})


@app.post("/channels/save", response_class=HTMLResponse)
def channel_save(request: Request,
                 name: str = Form(""), niche: str = Form(""), locale: str = Form("ru"),
                 target_tg: str = Form(""), vk_group_id: str = Form(""),
                 vk_token: str = Form(""), brand: str = Form(""),
                 mode: str = Form("auto"), posts_per_run: str = Form("2"),
                 posts_per_day: str = Form("5"), enabled: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    ch = {
        "name": name, "niche": niche, "locale": locale, "target_tg": target_tg,
        "vk_group_id": vk_group_id, "vk_token": vk_token, "brand": brand, "mode": mode,
        "posts_per_run": _int(posts_per_run, 2), "posts_per_day": _int(posts_per_day, 5),
        "enabled": enabled in ("on", "true", "1"),
    }
    try:
        store.upsert_channel(ch)
    except ValueError as e:
        niches = cfg.load_niches() or []
        return templates.TemplateResponse(
            "channel_form.html",
            {"request": request, "ch": ch, "niches": niches, "error": str(e)})
    return RedirectResponse("/", status_code=302)


@app.post("/channels/delete")
def channel_delete(request: Request, name: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    store.delete_channel(name)
    return RedirectResponse("/", status_code=302)


# ---------------------------------------------------------------- ниши
@app.get("/niches/new", response_class=HTMLResponse)
@app.get("/niches/edit/{nid}", response_class=HTMLResponse)
def niche_form(request: Request, nid: str = ""):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    n = {}
    if nid:
        for x in (cfg.load_niches() or []):
            if x.get("id") == nid:
                n = x
                break
    return templates.TemplateResponse(
        "niche_form.html", {"request": request, "n": n, "error": ""})


@app.post("/niches/save", response_class=HTMLResponse)
def niche_save(request: Request, id: str = Form(""), title: str = Form(""),
               prompt: str = Form(""), constraints: str = Form(""),
               image_style: str = Form(""), active: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    n = {"id": id, "title": title, "prompt": prompt, "constraints": constraints,
         "image_style": image_style, "active": active in ("on", "true", "1")}
    try:
        store.upsert_niche(n)
    except ValueError as e:
        return templates.TemplateResponse(
            "niche_form.html", {"request": request, "n": n, "error": str(e)})
    return RedirectResponse("/", status_code=302)


# ---------------------------------------------------------------- пинг токенов
@app.get("/api/ping")
def api_ping(request: Request, target_tg: str = "", vk_group_id: str = "",
             vk_token: str = "", tg_bot_token: str = ""):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    return JSONResponse({
        "tg": ping.check_tg(target_tg, bot_token=tg_bot_token),
        "vk": ping.check_vk(vk_group_id, token=vk_token),
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("control.app:app", host="127.0.0.1", port=8766, reload=False)
