# gui.py — окно Контент-Завода: вкладка «Нарезка» (ссылка→ролики) и вкладка «Публикация».
# Публикация: VK — автоматом; YouTube/TikTok/Instagram — полу-авто (откроет файл + страницы загрузки,
# описание копируется в буфер). Запуск:  pythonw gui.py

import os, sys, threading, traceback, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import customtkinter as ctk
import pipeline
import publish

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("green")

ACCENT = "#22c55e"; ACCENT_HOVER = "#16a34a"; CARD = "#1c1c22"
GREY = "#2a2a33"; GREY_HOVER = "#34343f"; MUTED = "#9aa0aa"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clip_action(ctrl, keycode, keysym):
    """Что делать по Ctrl+клавиша. None — не наше (пусть работает штатная привязка Tk).
    Если keysym латинский (v/c/x) — None: в латинской раскладке Tk обработает сам.
    Иначе (кириллица и пр.) мапим по ФИЗИЧЕСКОЙ клавише Windows: V=86, C=67, X=88."""
    if not ctrl:
        return None
    if keysym and keysym.lower() in ("v", "c", "x"):
        return None
    return {86: "paste", 67: "copy", 88: "cut"}.get(keycode)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Контент-Завод")
        self.geometry("780x820")
        self.minsize(720, 740)
        self.configure(fg_color="#121216")

        ctk.CTkLabel(self, text="🏭  Контент-Завод",
                     font=ctk.CTkFont(size=27, weight="bold")).pack(pady=(16, 2))

        self.tabs = ctk.CTkTabview(self, fg_color="#16161c",
                                   segmented_button_selected_color=ACCENT,
                                   segmented_button_selected_hover_color=ACCENT_HOVER)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(6, 14))
        self._build_cut(self.tabs.add("🎬  Нарезка"))
        self._build_pub(self.tabs.add("🚀  Публикация"))
        self._init_clipboard()  # Ctrl+C/V/X и правый клик работают в любой раскладке

    # ===================== БУФЕР ОБМЕНА (любая раскладка) =====================
    def _init_clipboard(self):
        # Ctrl+C/V/X в русской раскладке Tk не ловит (привязан к латинице) — чиним по keycode
        self.bind_all("<Control-KeyPress>", self._clip_hotkey, add="+")
        # правый клик → меню Вставить/Копировать/Вырезать (надёжный запасной путь)
        import tkinter as tk
        self._ctx = tk.Menu(self, tearoff=0)
        self._ctx.add_command(label="Вставить", command=lambda: self._ctx_do("<<Paste>>"))
        self._ctx.add_command(label="Копировать", command=lambda: self._ctx_do("<<Copy>>"))
        self._ctx.add_command(label="Вырезать", command=lambda: self._ctx_do("<<Cut>>"))
        self.bind_all("<Button-3>", self._ctx_show, add="+")

    def _clip_hotkey(self, e):
        act = clip_action(bool(e.state & 0x4), e.keycode, getattr(e, "keysym", ""))
        if not act:
            return None
        try:
            e.widget.event_generate({"paste": "<<Paste>>", "copy": "<<Copy>>",
                                     "cut": "<<Cut>>"}[act])
            return "break"
        except Exception:
            return None

    def _ctx_show(self, e):
        w = e.widget
        try:
            if w.winfo_class() in ("Entry", "Text", "TEntry"):
                self._ctx_widget = w
                w.focus_set()
                self._ctx.tk_popup(e.x_root, e.y_root)
        except Exception:
            pass
        finally:
            try:
                self._ctx.grab_release()
            except Exception:
                pass

    def _ctx_do(self, ev):
        w = getattr(self, "_ctx_widget", None)
        if w is not None:
            try:
                w.focus_set()
                w.event_generate(ev)
            except Exception:
                pass

    # ===================== ВКЛАДКА «НАРЕЗКА» =====================
    def _build_cut(self, root):
        card = ctk.CTkFrame(root, fg_color=CARD, corner_radius=18)
        card.pack(fill="x", padx=8, pady=(8, 12))

        ctk.CTkLabel(card, text="Ссылка на YouTube", anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(fill="x", padx=22, pady=(18, 6))
        self.url = ctk.CTkEntry(card, height=44, corner_radius=12,
                                placeholder_text="https://www.youtube.com/watch?v=...",
                                font=ctk.CTkFont(size=14))
        self.url.pack(fill="x", padx=22)

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=22, pady=(14, 6))
        self.count_lbl = ctk.CTkLabel(row, text="Сколько роликов:  10",
                                      font=ctk.CTkFont(size=13, weight="bold"))
        self.count_lbl.pack(side="left")
        self.slider = ctk.CTkSlider(row, from_=3, to=20, number_of_steps=17,
                                    command=self._on_slider, width=230, button_color=ACCENT,
                                    progress_color=ACCENT, button_hover_color=ACCENT_HOVER)
        self.slider.set(10); self.slider.pack(side="right")

        self.wm_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(card, text="Реклама канала на ролике (водяной знак)", variable=self.wm_var,
                        checkbox_width=20, checkbox_height=20, fg_color=ACCENT,
                        hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13)).pack(anchor="w", padx=22, pady=(12, 0))

        self.run_btn = ctk.CTkButton(card, text="Нарезать", height=50, corner_radius=14,
                                     font=ctk.CTkFont(size=17, weight="bold"),
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#08130b",
                                     command=self.start)
        self.run_btn.pack(fill="x", padx=22, pady=(10, 20))

        self.bar = ctk.CTkProgressBar(root, height=14, corner_radius=8, progress_color=ACCENT)
        self.bar.set(0); self.bar.pack(fill="x", padx=8, pady=(2, 6))
        self.status = ctk.CTkLabel(root, text="Готов к работе", font=ctk.CTkFont(size=14),
                                   text_color="#cdd2da")
        self.status.pack(pady=(0, 8))

        self.log = ctk.CTkTextbox(root, height=120, corner_radius=14, fg_color=CARD,
                                  font=ctk.CTkFont(size=12), text_color=MUTED)
        self.log.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self.log.insert("end", "Вставь ссылку, выбери число роликов, жми «Нарезать». Мозг — по подписке Claude.\n")
        self.log.configure(state="disabled")

        ctk.CTkButton(root, text="📂  Открыть папку с роликами", height=38, corner_radius=12,
                      fg_color=GREY, hover_color=GREY_HOVER, command=self.open_folder
                      ).pack(fill="x", padx=8, pady=(0, 8))

    def _on_slider(self, v):
        self.count_lbl.configure(text=f"Сколько роликов:  {int(round(v))}")

    def _log(self, msg):
        self.log.configure(state="normal"); self.log.insert("end", msg + "\n")
        self.log.see("end"); self.log.configure(state="disabled")

    def on_progress(self, msg, frac=None):
        self.after(0, lambda: self._apply(msg, frac))

    def _apply(self, msg, frac):
        self.status.configure(text=msg); self._log("• " + msg)
        if frac is not None:
            self.bar.set(max(0.0, min(1.0, frac)))

    def start(self):
        url = self.url.get().strip()
        if not url:
            self.status.configure(text="Сначала вставь ссылку"); return
        self.run_btn.configure(state="disabled", text="Работаю...")
        self.bar.set(0)
        n = int(round(self.slider.get()))
        wm = (publish.load_config().get("watermark") or "@narezkivid") if self.wm_var.get() else None
        threading.Thread(target=self._worker, args=(url, n, wm), daemon=True).start()

    def _worker(self, url, n, wm):
        try:
            out = pipeline.run(url, n, progress=self.on_progress, watermark=wm)
            self.after(0, lambda: self._done(out))
        except Exception as e:
            err = "".join(traceback.format_exception_only(type(e), e)).strip()
            self.after(0, lambda: self._fail(err))

    def _done(self, out):
        self.out_dir = out
        self.run_btn.configure(state="normal", text="Нарезать")
        self.status.configure(text="✓ Готово! Ролики в папке.")
        self._pub_refresh_folders()  # подтянуть новую папку во вкладку публикации

    def _fail(self, err):
        self.run_btn.configure(state="normal", text="Нарезать")
        self.bar.set(0); self.status.configure(text="Ошибка — смотри лог")
        self._log("❌ " + err)

    def open_folder(self):
        folder = getattr(self, "out_dir", publish.out_dir())
        try:
            os.makedirs(folder, exist_ok=True); os.startfile(folder)
        except Exception as e:
            self._log("❌ Не открыть папку: " + str(e))

    # ===================== ВКЛАДКА «ПУБЛИКАЦИЯ» =====================
    def _build_pub(self, root):
        self.pub_dir = None
        self.pub_clip = None
        self.pub_rows = {}

        top = ctk.CTkFrame(root, fg_color="transparent")
        top.pack(fill="x", padx=8, pady=(8, 6))
        ctk.CTkLabel(top, text="Папка:", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left")
        self.pub_folder_menu = ctk.CTkOptionMenu(top, values=["—"], command=self._pub_pick_folder,
                                                 fg_color=GREY, button_color=GREY,
                                                 button_hover_color=GREY_HOVER, width=380)
        self.pub_folder_menu.pack(side="left", padx=8)
        ctk.CTkButton(top, text="⟳", width=40, fg_color=GREY, hover_color=GREY_HOVER,
                      command=self._pub_refresh_folders).pack(side="left")

        body = ctk.CTkFrame(root, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8, pady=(2, 6))

        # слева — список роликов
        left = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        ctk.CTkLabel(left, text="Ролики (✓ = уже выложен)", anchor="w", text_color=MUTED,
                     font=ctk.CTkFont(size=12)).pack(fill="x", padx=12, pady=(10, 2))
        self.pub_list = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.pub_list.pack(fill="both", expand=True, padx=6, pady=(0, 8))

        # справа — описание + действия
        right = ctk.CTkFrame(body, fg_color=CARD, corner_radius=14, width=320)
        right.pack(side="right", fill="both")
        right.pack_propagate(False)
        ctk.CTkLabel(right, text="Описание ролика", anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(fill="x", padx=14, pady=(12, 4))
        self.pub_desc = ctk.CTkTextbox(right, height=150, corner_radius=10, fg_color="#15151a",
                                       font=ctk.CTkFont(size=12), text_color="#d7dbe2", wrap="word")
        self.pub_desc.pack(fill="x", padx=14)
        self.pub_desc.insert("end", "Выбери ролик слева.")
        ctk.CTkButton(right, text="📋 Копировать описание", height=34, corner_radius=10,
                      fg_color=GREY, hover_color=GREY_HOVER, command=self._pub_copy
                      ).pack(fill="x", padx=14, pady=(8, 12))

        cbrow = ctk.CTkFrame(right, fg_color="transparent")
        cbrow.pack(fill="x", padx=14)
        self.cb = {}
        for code, name, default in [("yt", "YouTube", True), ("tt", "TikTok", True),
                                    ("ig", "Instagram", True)]:
            var = ctk.BooleanVar(value=default)
            ctk.CTkCheckBox(cbrow, text=name, variable=var, checkbox_width=20, checkbox_height=20,
                            fg_color=ACCENT, hover_color=ACCENT_HOVER,
                            font=ctk.CTkFont(size=12)).pack(anchor="w", pady=2)
            self.cb[code] = var

        ctk.CTkButton(right, text="🖐  Открыть файл + сервисы", height=42, corner_radius=12,
                      font=ctk.CTkFont(size=14, weight="bold"), fg_color="#3b82f6",
                      hover_color="#2563eb", command=self._pub_manual
                      ).pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkButton(right, text="✓ Отметить выложенным", height=34, corner_radius=10,
                      fg_color=GREY, hover_color=GREY_HOVER, command=self._pub_mark
                      ).pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkButton(right, text="🚀  Опубликовать в VK", height=42, corner_radius=12,
                      font=ctk.CTkFont(size=14, weight="bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, text_color="#08130b", command=self._pub_vk
                      ).pack(fill="x", padx=14, pady=(2, 6))

        self.pub_status = ctk.CTkLabel(root, text="", font=ctk.CTkFont(size=12), text_color=MUTED)
        self.pub_status.pack(pady=(0, 6))
        self._pub_refresh_folders()

    def _pub_say(self, msg):
        self.pub_status.configure(text=msg)

    def _pub_refresh_folders(self):
        folders = publish.list_folders()
        self._pub_map = {os.path.basename(p): p for p in folders}
        names = list(self._pub_map.keys()) or ["— нет готовых папок —"]
        self.pub_folder_menu.configure(values=names)
        self.pub_folder_menu.set(names[0])
        if self._pub_map:
            self._pub_pick_folder(names[0])
        else:
            self.pub_dir = None
            for w in self.pub_list.winfo_children():
                w.destroy()

    def _pub_pick_folder(self, name):
        self.pub_dir = self._pub_map.get(name)
        self.pub_clip = None
        self._pub_rebuild_list()

    def _pub_rebuild_list(self):
        for w in self.pub_list.winfo_children():
            w.destroy()
        self.pub_rows = {}
        if not self.pub_dir:
            return
        for fname, st in publish.clip_status(self.pub_dir):
            badge = " ".join((publish.PLATFORM_NAMES[k] + ("✓" if st[k] else "·"))
                             for k in ("vk", "yt", "tt", "ig"))
            btn = ctk.CTkButton(self.pub_list, text=f"{fname}\n{badge}", anchor="w",
                                height=44, corner_radius=8, fg_color=GREY, hover_color=GREY_HOVER,
                                font=ctk.CTkFont(size=12), command=lambda f=fname: self._pub_select(f))
            btn.pack(fill="x", pady=3, padx=2)
            self.pub_rows[fname] = btn

    def _pub_select(self, fname):
        self.pub_clip = fname
        for f, b in self.pub_rows.items():
            b.configure(fg_color=(ACCENT if f == fname else GREY),
                        text_color=("#08130b" if f == fname else "white"))
        try:
            title, desc, tags = publish._caption_for(self.pub_dir, fname, publish.load_config())
            text = f"{title}\n\n{desc}"
        except Exception as e:
            text = "Ошибка описания: " + str(e)
        self.pub_desc.delete("1.0", "end"); self.pub_desc.insert("end", text)

    def _pub_copy(self):
        txt = self.pub_desc.get("1.0", "end").strip()
        if txt:
            self.clipboard_clear(); self.clipboard_append(txt); self.update()
            self._pub_say("Описание скопировано в буфер ✓ (Ctrl+V)")

    def _checked(self):
        return [c for c, v in self.cb.items() if v.get()]

    def _pub_manual(self):
        if not (self.pub_dir and self.pub_clip):
            self._pub_say("Сначала выбери ролик слева"); return
        self._pub_copy()
        path = os.path.join(self.pub_dir, self.pub_clip)
        publish.reveal_in_explorer(path)
        publish.open_upload_pages(self._checked())
        names = ", ".join(publish.PLATFORM_NAMES[c] for c in self._checked()) or "—"
        self._pub_say(f"Открыл файл и сервисы ({names}). Перетащи видео, вставь описание (Ctrl+V).")

    def _pub_mark(self):
        if not (self.pub_dir and self.pub_clip):
            self._pub_say("Сначала выбери ролик"); return
        for c in self._checked():
            publish.mark_manual(self.pub_dir, self.pub_clip, c)
        self._pub_rebuild_list()
        self._pub_say("Отмечено как выложено ✓")

    def _pub_vk(self):
        if not (self.pub_dir and self.pub_clip):
            self._pub_say("Сначала выбери ролик"); return
        self._pub_say("Заливаю в VK...")
        d, f = self.pub_dir, self.pub_clip
        threading.Thread(target=self._pub_vk_worker, args=(d, f), daemon=True).start()

    def _pub_vk_worker(self, d, f):
        try:
            res = publish.publish_clip(d, f, "vk", draft=False)
            self.after(0, lambda: (self._pub_rebuild_list(),
                                   self._pub_say("VK: опубликовано ✓  " + res.get("link", ""))))
        except Exception as e:
            msg = "".join(traceback.format_exception_only(type(e), e)).strip()
            self.after(0, lambda: self._pub_say("VK ошибка: " + msg))

if __name__ == "__main__":
    App().mainloop()
