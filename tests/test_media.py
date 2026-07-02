import io
from pathlib import Path

from PIL import Image


def _put_media(app, name: str, size=(1600, 1200), color=(255, 0, 0)) -> None:
    media_dir = Path(app.state.bridge.colmgr.col.media.dir())
    img = Image.new("RGB", size, color)
    img.save(media_dir / name)


def test_media_grayscale_webp_resized(client, app):
    _put_media(app, "map.png")
    resp = client.get("/v1/media/map.png")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/webp"
    assert "immutable" in resp.headers["cache-control"]
    img = Image.open(io.BytesIO(resp.content))
    assert img.width == 1080
    # Pillow's WebP codec always decodes back to RGB (mode "L" is not
    # round-tripped through WebP), so we assert grayscale by checking the
    # pixels themselves are neutral (R == G == B) rather than img.mode.
    px = img.convert("RGB").getpixel((0, 0))
    assert px[0] == px[1] == px[2]


def test_media_small_image_not_upscaled(client, app):
    _put_media(app, "icon.png", size=(64, 64))
    img = Image.open(io.BytesIO(client.get("/v1/media/icon.png").content))
    assert img.width == 64


def test_media_missing_404(client):
    assert client.get("/v1/media/nope.png").status_code == 404


def test_media_traversal_404(client, app):
    _put_media(app, "map.png")
    assert client.get("/v1/media/..%2F..%2Fetc%2Fpasswd").status_code == 404


def test_media_traversal_reaches_guard_404(client, app):
    # The ..%2F.. form above is rejected by Starlette's router (a path
    # param can't contain a decoded '/'), so it never reaches the handler.
    # "%2E%2E" URL-decodes to ".." as a single segment, which DOES reach
    # the handler as filename == ".." and is stopped by the
    # .resolve()/is_relative_to guard -- exercising the actual defense.
    _put_media(app, "map.png")
    assert client.get("/v1/media/%2E%2E").status_code == 404


def test_media_non_image_404(client, app):
    media_dir = Path(app.state.bridge.colmgr.col.media.dir())
    (media_dir / "clip.mp3").write_bytes(b"ID3\x04" + b"\x00" * 64)
    assert client.get("/v1/media/clip.mp3").status_code == 404
