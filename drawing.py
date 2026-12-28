"""Render raster inputs in memory without relying on the task's PDF tools."""
import io
import json
from PIL import Image


def raster(data, page, crop):
    if page != 1:
        raise ValueError("Raster images only have page 1")
    left, top, right, bottom = json.loads(crop)
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("Crop must be within 0..1 and have positive area")
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as src:
        w, h = src.size
        if w * h > 40_000_000:
            raise ValueError("Image exceeds 40 megapixels")
        part = src.crop((left*w, top*h, right*w, bottom*h))
        if min(part.size) < 1:
            raise ValueError("Crop is smaller than a pixel")
        part.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        rgba = part.convert("RGBA")
        canvas = Image.new("RGB", part.size, "white")
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        out = io.BytesIO()
        canvas.save(out, "JPEG", quality=88)
        return out.getvalue()
