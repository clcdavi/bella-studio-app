"""Guardado de imágenes subidas. Re-codifica (quita EXIF/GPS) y limita tamaño.

Beta: disco local servido en /media. Para escalar, reemplazar `save_image` por
una subida a R2/S3 manteniendo la misma firma.
"""

import io
import threading
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

MAX_SIDE = 1600
# Máximo de píxeles por formato. Una imagen de pocos KB puede ocupar cientos de MB al
# abrirse. JPEG admite más porque se decodifica ya reducido (`draft`).
MAX_PIXELS = {"JPEG": 50_000_000, "MPO": 50_000_000, "PNG": 25_000_000, "WEBP": 25_000_000}
# De a una por proceso: acota la memoria aunque lleguen varias subidas juntas.
_decoding = threading.Semaphore(1)


TOO_LARGE = "La imagen tiene demasiada resolución. Probá con una más chica"


class InvalidImage(ValueError):
    pass


def media_root() -> Path:
    root = Path(get_settings().media_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _decode(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))  # solo lee la cabecera
    if img.format not in MAX_PIXELS:
        raise InvalidImage("Formato no soportado (usá JPG, PNG o WEBP)")
    if img.width * img.height > MAX_PIXELS[img.format]:
        raise InvalidImage(TOO_LARGE)
    img.draft("RGB", (MAX_SIDE, MAX_SIDE))
    img = img.convert("RGB") if img.mode != "RGB" else img
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return ImageOps.exif_transpose(img)


def save_image(data: bytes, folder: str) -> str:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise InvalidImage(f"La imagen supera {s.max_upload_mb} MB")
    try:
        with _decoding:
            img = _decode(data)
    except Image.DecompressionBombError as exc:
        raise InvalidImage(TOO_LARGE) from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise InvalidImage("Archivo no es una imagen válida") from exc
    target_dir = media_root() / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(target_dir / name, "JPEG", quality=82, optimize=True)
    return f"{s.public_base_url.rstrip('/')}/media/{folder}/{name}"
