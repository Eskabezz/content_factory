# dashboard.py — окно мониторинга бота: кто обрабатывается, очередь, метрики.
# Читает bot_state.json (его пишет bot.py). Обновляется каждые 2 сек. Запуск: pythonw dashboard.py
import os, json, time
import customtkinter as ctk

ctk.set_appearance_mode("dark"); ctk.set_default_color_theme("green")
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_state.json")
ACCENT = "#22c55e"; CARD = "#1c1c22"; MUTED = "#9aa0aa"

class Dash(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Нарезалов — дашборд")
        self.geometry("540x600"); self.configure(fg_color="#121216")
        ctk.CTkLabel(self, text="📊  Дашборд бота", font=ctk.CTkFont(size=24, weight="bold")).pack(pady=(18, 6))
        self.status = ctk.CTkLabel(self, text="…", font=ctk.CTkFont(size=18, weight="bold")); self.status.pack(pady=4)
        self.cur = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=14), text_color="#cdd2da",
                                wraplength=480, justify="center"); self.cur.pack(pady=(0, 8))

        row = ctk.CTkFrame(self, fg_color="transparent"); row.pack(pady=8)
        self.m_users = self._metric(row, "Пользователей")
        self.m_videos = self._metric(row, "Нарезано видео")
        self.m_queue = self._metric(row, "В очереди")

        ctk.CTkLabel(self, text="Очередь:", anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(fill="x", padx=26, pady=(12, 2))
        self.qbox = ctk.CTkTextbox(self, height=220, fg_color=CARD, corner_radius=12,
                                   font=ctk.CTkFont(size=13)); self.qbox.pack(fill="both", expand=True, padx=26, pady=(0, 10))
        self.foot = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=11), text_color="#6b7280"); self.foot.pack(pady=(0, 8))
        self.refresh()

    def _metric(self, parent, label):
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12, width=158, height=82)
        f.pack(side="left", padx=6); f.pack_propagate(False)
        val = ctk.CTkLabel(f, text="0", font=ctk.CTkFont(size=28, weight="bold"), text_color=ACCENT)
        val.pack(pady=(12, 0))
        ctk.CTkLabel(f, text=label, font=ctk.CTkFont(size=11), text_color=MUTED).pack()
        return val

    def refresh(self):
        try:
            s = json.load(open(STATE, encoding="utf-8-sig"))
        except Exception:
            s = None
        if not s:
            self.status.configure(text="Бот не запущен / нет данных", text_color=MUTED)
            self.cur.configure(text="")
        else:
            cur = s.get("current")
            if cur:
                mins = (int(time.time()) - cur.get("started", 0)) // 60
                self.status.configure(text="🟢  Обрабатывается", text_color=ACCENT)
                self.cur.configure(text=f"{cur.get('name')} — {cur.get('n')} роликов · идёт {mins} мин")
            else:
                self.status.configure(text="⚪  Простой (ждёт заказы)", text_color=MUTED)
                self.cur.configure(text="")
            self.m_users.configure(text=str(s.get("users_total", 0)))
            self.m_videos.configure(text=str(s.get("videos_total", 0)))
            self.m_queue.configure(text=str(s.get("queue_len", 0)))
            q = s.get("queue", [])
            self.qbox.delete("1.0", "end")
            self.qbox.insert("end", "".join(f"{i}. {w.get('name')} — {w.get('n')} роликов\n"
                                            for i, w in enumerate(q, 1)) or "пусто")
            self.foot.configure(text="обновлено: " + time.strftime("%H:%M:%S"))
        self.after(2000, self.refresh)

if __name__ == "__main__":
    Dash().mainloop()
