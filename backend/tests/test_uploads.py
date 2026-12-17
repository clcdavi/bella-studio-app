import io

from PIL import Image

from tests.conftest import register


def _jpeg(size=(2400, 1200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 80, 120)).save(buf, "JPEG")
    return buf.getvalue()


async def test_upload_image_resized_and_served(client, salon, tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    sid = salon["salon"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/uploads",
        files={"file": ("foto.jpg", _jpeg(), "image/jpeg")},
        headers=salon["owner"],
    )
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    assert f"/media/{sid}/" in url
    saved = list((tmp_path / sid).iterdir())
    assert len(saved) == 1
    assert max(Image.open(saved[0]).size) == 1600


async def test_upload_rejects_non_image(client, salon):
    sid = salon["salon"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/uploads",
        files={"file": ("x.jpg", b"<?php echo 1; ?>", "image/jpeg")},
        headers=salon["owner"],
    )
    assert r.status_code == 422


async def test_upload_requires_owner(client, salon):
    cli = await register(client, "cli@test.com")
    sid = salon["salon"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/uploads",
        files={"file": ("foto.jpg", _jpeg((10, 10)), "image/jpeg")},
        headers=cli,
    )
    assert r.status_code == 403
