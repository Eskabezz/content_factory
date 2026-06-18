# Публикаторы фото-постов фото-завода: Telegram-канал и стена VK.
# Каждый модуль даёт publish_photo(...) -> {"post_id", "link"}.
from . import tg, vk, pinterest

# Реестр площадок: имя -> функция публикации фото.
PUBLISHERS = {"tg": tg.publish_photo, "vk": vk.publish_photo, "pinterest": pinterest.publish_photo}

# Альбомные публикаторы (2-10 фото одним постом) — для травел-ниши.
ALBUM_PUBLISHERS = {"tg": tg.publish_album, "vk": vk.publish_album, "pinterest": pinterest.publish_album}
