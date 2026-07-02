from __future__ import annotations

import io
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from PIL import Image, UnidentifiedImageError

from ..app import AppState, get_app_state

router = APIRouter()

_MAX_WIDTH = 1080  # LP III panel width; anything larger is wasted bytes


@router.get("/media/{filename}")
async def media(filename: str, state: AppState = Depends(get_app_state)) -> Response:
    async with state.colmgr.lock:
        media_dir = Path(state.colmgr.col.media.dir()).resolve()
    target = (media_dir / filename).resolve()
    if not target.is_relative_to(media_dir) or not target.is_file():
        raise HTTPException(status_code=404)
    try:
        img = Image.open(target)
        img.load()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=404, detail="not a servable image")
    img = img.convert("L")
    if img.width > _MAX_WIDTH:
        img = img.resize((_MAX_WIDTH, round(img.height * _MAX_WIDTH / img.width)))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=80)
    return Response(
        content=buf.getvalue(),
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
