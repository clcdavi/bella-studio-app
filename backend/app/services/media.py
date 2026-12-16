"""Guardado de imágenes subidas. Re-codifica (quita EXIF/GPS) y limita tamaño.

Beta: disco local servido en /media. Para escalar, reemplazar `save_image` por
una subida a R2/S3 manteniendo la misma firma.
"""

import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

MAX_SIDE = 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}


class InvalidImage(ValueError):
    pass


def media_root() -> Path:
    root = Path(get_settings().media_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_image(data: bytes, folder: str) -> str:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise InvalidImage(f"La imagen supera {s.max_upload_mb} MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidImage("Archivo no es una imagen válida") from exc
    if img.format not in ALLOWED_FORMATS:
        raise InvalidImage("Formato no soportado (usá JPG, PNG o WEBP)")

    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    target_dir = media_root() / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(target_dir / name, "JPEG", quality=82, optimize=True)
    return f"{s.public_base_url.rstrip('/')}/media/{folder}/{name}"
