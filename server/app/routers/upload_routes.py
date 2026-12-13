"""商品图片上传。

设计：
- 只收 jpeg / png / webp，靠文件头魔数判断，不信 Content-Type；
- 单文件上限 5 MB，文件名由服务端生成（uuid），绝不采用客户端文件名；
- 落盘到 server/uploads/，静态挂载在 /uploads，前端拿到的相对路径可直接 <img src>；
- 上传本身要求登录，但没有绑定到某个挂单上：先传图拿 URL，发布时再带上 imageUrl。

这样即使有人伪造 Content-Type 把 .php 塞进来，也只会得到「不支持的文件类型」。
"""
import os
import uuid

from fastapi import APIRouter, Depends, File, UploadFile

from ..errors import ApiError, ok
from ..security import current_uid

router = APIRouter(tags=["上传"])

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "uploads")
MAX_BYTES = 5 * 1024 * 1024
CHUNK = 64 * 1024

# 魔数 -> (扩展名, 说明)
_MAGIC = [
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
]


def _sniff(head: bytes) -> tuple[str, str] | None:
    for magic, ext, mime in _MAGIC:
        if head.startswith(magic):
            return ext, mime
    # webp: RIFF....WEBP
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


@router.post("/uploads", summary="上传商品图片（multipart/form-data）")
async def upload_image(file: UploadFile = File(...), uid: str = Depends(current_uid)):
    head = await file.read(16)
    sniffed = _sniff(head or b"")
    if not sniffed:
        raise ApiError(400, 40002, "只支持 jpg / png / webp 图片")
    ext, _mime = sniffed

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = f"{uuid.uuid4().hex[:16]}.{ext}"
    path = os.path.join(UPLOAD_DIR, name)

    size = 0
    try:
        with open(path, "wb") as out:
            out.write(head)
            size += len(head)
            while True:
                chunk = await file.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ApiError(413, 41300, "图片不能超过 5 MB")
                out.write(chunk)
    except ApiError:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    except OSError as exc:  # 磁盘满、权限等
        raise ApiError(500, 50000, "图片保存失败，请重试") from exc
    finally:
        await file.close()

    if size == 0:
        try:
            os.remove(path)
        except OSError:
            pass
        raise ApiError(400, 40002, "上传的文件是空的")

    return ok({"url": f"/uploads/{name}", "size": size, "ext": ext})
