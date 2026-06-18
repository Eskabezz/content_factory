# notify.py — короткие уведомления админу в Telegram (ошибки, сводки автопилота).
import requests
import cfg


def notify(text, log=print):
    """Отправить сообщение админу (tg_admin_id) ботом. Тихо игнорит, если не настроено."""
    c = cfg.load()
    token = c.get("tg_bot_token")
    admin = c.get("tg_admin_id")
    if not token or not admin:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": str(admin), "text": text[:4000], "disable_web_page_preview": True},
            timeout=30).json()
        return bool(r.get("ok"))
    except Exception as e:
        log(f"[notify] не смог отправить: {e}")
        return False


if __name__ == "__main__":
    print("notify:", notify("✅ Тест уведомления от фото-завода."))
