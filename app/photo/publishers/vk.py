# Публикация фото-поста на стену сообщества VK (классическая цепочка).
# Нужен ПОЛЬЗОВАТЕЛЬСКИЙ токен со scope: photos, wall, groups, offline.
# draft=True — фото только загружается, пост на стену НЕ публикуется.
import time
import requests
import cfg
from publish import _vk_call, _vk_group_id_from_token


def publish_photo(image_path, caption, group_id=None, cfg_=None, draft=False, token=None):
    """Загружает фото и постит на стену сообщества VK. Возвращает {post_id, link}.
    token — ключ конкретной группы (ключ сообщества) либо общий vk_token из конфига."""
    cfg_ = cfg_ or cfg
    token = token or cfg_.get("vk_token")
    if not token:
        raise RuntimeError("Нет vk_token / ключа сообщества (нужны права: фото, стена, управление).")

    gid = str(group_id or cfg_.get("vk_group_id") or "").lstrip("-")
    if not gid:
        gid = _vk_group_id_from_token(token)

    # 1-2) Загрузка фото на сервер VK с ретраями: иногда VK возвращает пустой photo
    # ("[]") — это значит файл не принят, нужно повторить со свежим upload-сервером.
    upl = None
    for attempt in range(3):
        up = _vk_call("photos.getWallUploadServer", token, group_id=gid)
        with open(image_path, "rb") as f:
            upl = requests.post(up["upload_url"],
                                files={"photo": ("photo.png", f, "image/png")},
                                timeout=120).json()
        if upl.get("photo") and upl.get("photo") not in ("", "[]"):
            break
        time.sleep(2)
    if not upl or not upl.get("photo") or upl.get("photo") in ("", "[]"):
        raise RuntimeError(f"VK: загрузка фото не удалась (photo пустой): {upl}")

    # 3) Сохранение загруженного фото в сообществе.
    saved = _vk_call(
        "photos.saveWallPhoto", token,
        group_id=gid,
        server=upl["server"], photo=upl["photo"], hash=upl["hash"],
    )[0]
    owner_id = saved["owner_id"]
    photo_id = saved["id"]

    # 4) Черновик — не публикуем пост на стену.
    if draft:
        return {"post_id": None, "link": "(черновик: фото загружено, пост не опубликован)"}

    # Публикация поста на стену от имени сообщества.
    post = _vk_call(
        "wall.post", token,
        owner_id=f"-{gid}", from_group=1,
        message=caption or "",
        attachments=f"photo{owner_id}_{photo_id}",
    )
    post_id = post["post_id"]
    return {"post_id": post_id, "link": f"https://vk.com/wall-{gid}_{post_id}"}


def _upload_one(image_path, token, gid):
    """Загрузить+сохранить одно фото в сообществе. Возвращает 'photo{owner}_{id}'."""
    upl = None
    for _ in range(3):
        up = _vk_call("photos.getWallUploadServer", token, group_id=gid)
        with open(image_path, "rb") as f:
            upl = requests.post(up["upload_url"],
                                files={"photo": ("photo.jpg", f, "image/jpeg")},
                                timeout=120).json()
        if upl.get("photo") and upl.get("photo") not in ("", "[]"):
            break
        time.sleep(2)
    if not upl or not upl.get("photo") or upl.get("photo") in ("", "[]"):
        raise RuntimeError(f"VK: загрузка фото не удалась (photo пустой): {upl}")
    saved = _vk_call("photos.saveWallPhoto", token, group_id=gid,
                     server=upl["server"], photo=upl["photo"], hash=upl["hash"])[0]
    return f"photo{saved['owner_id']}_{saved['id']}"


def publish_album(image_paths, caption, group_id=None, cfg_=None, draft=False, token=None):
    """Загружает 2-10 фото и постит их одним постом на стену сообщества VK."""
    cfg_ = cfg_ or cfg
    token = token or cfg_.get("vk_token")
    if not token:
        raise RuntimeError("Нет vk_token / ключа сообщества (нужны права: фото, стена, управление).")
    gid = str(group_id or cfg_.get("vk_group_id") or "").lstrip("-")
    if not gid:
        gid = _vk_group_id_from_token(token)

    attachments = [_upload_one(p, token, gid) for p in image_paths[:10]]
    if draft:
        return {"post_id": None, "link": "(черновик: фото загружены, пост не опубликован)"}
    post = _vk_call("wall.post", token, owner_id=f"-{gid}", from_group=1,
                    message=caption or "", attachments=",".join(attachments))
    post_id = post["post_id"]
    return {"post_id": post_id, "link": f"https://vk.com/wall-{gid}_{post_id}"}
