# -*- coding: utf-8 -*-
"""Локальный веб-дашборд фото-завода на стандартной библиотеке (без Flask, без pip).

Запуск:
    & "C:\\Users\\YOU\\AppData\\Local\\Programs\\Python\\Python311\\python.exe" dashboard_web.py
Открыть в браузере: http://127.0.0.1:8765
"""

# Чтобы работали импорты cfg / photo.* при запуске файла напрямую,
# добавляем корень app\ в sys.path (родитель папки photo\).
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import html
import time
import traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

# Внутренние модули завода (контракты заданы заранее).
from photo import store, stats  # budget доступен, но всё нужное уже есть в stats.summary

# Настройки сервера.
HOST = "127.0.0.1"
PORT = 8765


# ---------------------------------------------------------------------------
# Вспомогательные функции форматирования
# ---------------------------------------------------------------------------

def _fmt_ts(ts):
    """Превращаем unix-время в читаемую строку. При сбое возвращаем '—'."""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(ts)))
    except Exception:
        return "—"


def _esc(value):
    """Экранируем значение для безопасной вставки в HTML."""
    return html.escape("" if value is None else str(value))


def _num(value):
    """Аккуратное число для таблицы (целые без точки, остальное как есть)."""
    try:
        f = float(value)
        if f == int(f):
            return str(int(f))
        return ("%.2f" % f)
    except Exception:
        return _esc(value)


# ---------------------------------------------------------------------------
# Рендер HTML
# ---------------------------------------------------------------------------

# Тёмная тема, аккуратные карточки и таблица, моноширинные числа. Без CDN.
CSS = """
:root{
  --bg:#0f1117; --panel:#171a23; --panel2:#1d212c; --border:#272c3a;
  --text:#e6e9ef; --muted:#8b93a7; --accent:#5b9dff; --good:#43d17a; --warn:#ffb454;
}
*{box-sizing:border-box;}
body{
  margin:0; background:var(--bg); color:var(--text);
  font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
  font-size:14px; line-height:1.45;
}
.wrap{max-width:1100px; margin:0 auto; padding:24px 20px 60px;}
header{display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:20px;}
h1{font-size:20px; margin:0; font-weight:600; letter-spacing:.2px;}
.upd{color:var(--muted); font-size:12px;}
.cards{display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin-bottom:26px;}
.card{background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:16px 18px;}
.card .label{color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.6px;}
.card .value{font-size:28px; font-weight:600; margin-top:6px; font-variant-numeric:tabular-nums;
  font-family:"SF Mono",Consolas,"Liberation Mono",Menlo,monospace;}
.card .value.good{color:var(--good);} .card .value.accent{color:var(--accent);} .card .value.warn{color:var(--warn);}
h2{font-size:15px; font-weight:600; margin:0 0 12px; color:var(--text);}
.section{margin-bottom:30px;}
table{width:100%; border-collapse:collapse; background:var(--panel); border:1px solid var(--border);
  border-radius:12px; overflow:hidden;}
th,td{padding:10px 14px; text-align:left; border-bottom:1px solid var(--border);}
th{background:var(--panel2); color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:.4px;}
tr:last-child td{border-bottom:none;}
td.num{text-align:right; font-variant-numeric:tabular-nums;
  font-family:"SF Mono",Consolas,"Liberation Mono",Menlo,monospace;}
tbody tr:hover{background:var(--panel2);}
.niche{color:var(--muted); font-size:12px;}
.badge{display:inline-block; padding:2px 9px; border-radius:999px; font-size:11px; font-weight:600;
  background:var(--panel2); border:1px solid var(--border); color:var(--muted);}
.err{background:#2a1518; border:1px solid #5a2730; color:#ffb4b4; padding:16px 18px; border-radius:12px;
  white-space:pre-wrap; font-family:Consolas,monospace; font-size:12px;}
.empty{color:var(--muted); padding:14px; background:var(--panel); border:1px solid var(--border); border-radius:12px;}
"""


def _render_error(title, exc_text):
    """HTML-блок с ошибкой (вместо падения сервера)."""
    return (
        '<div class="section"><h2>%s</h2><div class="err">%s</div></div>'
        % (_esc(title), _esc(exc_text))
    )


def _render_summary_cards(s):
    """Верхние карточки сводки: потрачено $, картинок сегодня, в очереди."""
    return (
        '<div class="cards">'
        '<div class="card"><div class="label">Потрачено сегодня</div>'
        '<div class="value good">$%s</div></div>'
        '<div class="card"><div class="label">Картинок сегодня</div>'
        '<div class="value accent">%s</div></div>'
        '<div class="card"><div class="label">В очереди (pending)</div>'
        '<div class="value warn">%s</div></div>'
        '</div>'
        % (
            _num(s.get("spend_today_usd", 0)),
            _num(s.get("images_today", 0)),
            _num(s.get("queue_pending", 0)),
        )
    )


def _render_channels(channels):
    """Таблица по каналам."""
    if not channels:
        return '<div class="section"><h2>Каналы</h2><div class="empty">Нет данных по каналам.</div></div>'
    rows = []
    for ch in channels:
        rows.append(
            "<tr>"
            '<td>%s</td>'
            '<td class="niche">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            "</tr>"
            % (
                _esc(ch.get("name")),
                _esc(ch.get("niche")),
                _num(ch.get("tg_subscribers", 0)),
                _num(ch.get("vk_subscribers", 0)),
                _num(ch.get("posted_total", 0)),
                _num(ch.get("posted_today", 0)),
                _num(ch.get("vk_views_total", 0)),
                _num(ch.get("vk_likes_total", 0)),
            )
        )
    return (
        '<div class="section"><h2>Каналы</h2><table>'
        "<thead><tr>"
        "<th>Канал</th><th>Ниша</th><th>TG подписчики</th><th>VK подписчики</th>"
        "<th>Постов всего</th><th>Постов сегодня</th><th>VK просмотры</th><th>VK лайки</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _render_posts():
    """Блок «последние 10 постов» из store.list_posts(limit=10)."""
    try:
        posts = store.list_posts(limit=10)
    except Exception:
        return _render_error("Последние посты", traceback.format_exc())

    if not posts:
        return '<div class="section"><h2>Последние посты</h2><div class="empty">Постов пока нет.</div></div>'

    rows = []
    for p in posts:
        # Поддерживаем как dict, так и объект с атрибутами.
        def g(key):
            if isinstance(p, dict):
                return p.get(key)
            return getattr(p, key, None)

        rows.append(
            "<tr>"
            '<td><span class="badge">%s</span></td>'
            "<td>%s</td>"
            '<td class="niche">%s</td>'
            "<td>%s</td>"
            '<td class="niche">%s</td>'
            "</tr>"
            % (
                _esc(g("status")),
                _esc(g("channel")),
                _esc(g("niche")),
                _esc(g("title")),
                _fmt_ts(g("created_ts")),
            )
        )
    return (
        '<div class="section"><h2>Последние посты</h2><table>'
        "<thead><tr><th>Статус</th><th>Канал</th><th>Ниша</th><th>Заголовок</th><th>Создан</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def render_page():
    """Собираем всю HTML-страницу. Любые ошибки ловим и показываем текстом."""
    now_str = _fmt_ts(time.time())

    body_parts = []
    updated_label = now_str

    try:
        s = stats.summary()
        if not isinstance(s, dict):
            raise ValueError("stats.summary() вернул не dict: %r" % type(s))
        updated_label = _fmt_ts(s.get("updated_ts", time.time()))
        body_parts.append(_render_summary_cards(s))
        body_parts.append(_render_channels(s.get("channels") or []))
    except Exception:
        body_parts.append(_render_error("Ошибка получения сводки (stats.summary)", traceback.format_exc()))

    # Блок постов рендерим отдельно, чтобы его ошибка не ломала остальное.
    body_parts.append(_render_posts())

    page = (
        "<!DOCTYPE html><html lang='ru'><head>"
        "<meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<meta http-equiv='refresh' content='30'>"
        "<title>Фото-завод · дашборд</title>"
        "<style>" + CSS + "</style>"
        "</head><body><div class='wrap'>"
        "<header><h1>Фото-завод · дашборд</h1>"
        "<div class='upd'>Обновлено: %s · автообновление 30с</div></header>"
        % _esc(updated_label)
        + "".join(body_parts)
        + "</div></body></html>"
    )
    return page


# ---------------------------------------------------------------------------
# HTTP-обработчик
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    """Обработчик запросов: GET / (HTML) и GET /api (JSON)."""

    def _send(self, code, body_bytes, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body_bytes)))
        self.end_headers()
        self.wfile.write(body_bytes)

    def do_GET(self):
        # Отрезаем query-string, если есть.
        path = self.path.split("?", 1)[0].rstrip("/")
        try:
            if path == "/api" or path == "/api/":
                self._handle_api()
            elif path == "" or path == "/":
                self._handle_index()
            else:
                self._send(404, "404 — не найдено".encode("utf-8"),
                           "text/plain; charset=utf-8")
        except Exception:
            # Гарантия: сервер не падает, отдаём текст ошибки.
            try:
                self._send(200, traceback.format_exc().encode("utf-8"),
                           "text/plain; charset=utf-8")
            except Exception:
                pass

    def _handle_index(self):
        try:
            html_text = render_page()
        except Exception:
            html_text = "<pre>" + html.escape(traceback.format_exc()) + "</pre>"
        self._send(200, html_text.encode("utf-8"), "text/html; charset=utf-8")

    def _handle_api(self):
        try:
            data = stats.summary()
        except Exception:
            data = {"error": traceback.format_exc()}
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self._send(200, body, "application/json; charset=utf-8")

    def log_message(self, fmt, *args):
        # Тихий лог: одна короткая строка вместо стандартного шумного формата.
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

def main():
    """Поднимаем сервер и держим его до Ctrl+C."""
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("Дашборд: http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановка дашборда…")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
