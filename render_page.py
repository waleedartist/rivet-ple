"""Task-side PDF or image crop. Only the temporary JPEG crosses the bridge."""

import json
import sys
import tempfile


def render(path, page, box):
    # Newer versions warn on the legacy alias. The evaluator combines stderr
    # with stdout, where the caller expects only the temporary filename.
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    with fitz.open(path) as document:
        if page < 1 or page > len(document):
            raise ValueError(f"Expected a page between 1 and {len(document)}")
        sheet = document[page - 1]
        bounds = sheet.rect
        left, top, right, bottom = box
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError("Crop must be [left,top,right,bottom] within 0..1")
        crop = fitz.Rect(
            left * bounds.width, top * bounds.height, right * bounds.width, bottom * bounds.height
        )
        scale = min(16, 1800 / max(crop.width, crop.height))
        pix = sheet.get_pixmap(
            matrix=fitz.Matrix(scale, scale), clip=crop, colorspace=fitz.csRGB, alpha=False
        )
        data = pix.tobytes("jpeg", jpg_quality=88)
        with tempfile.NamedTemporaryFile(
            prefix="rivet-", suffix=".jpg", dir="/tmp", delete=False
        ) as out:
            out.write(data)
            return out.name


if __name__ == "__main__":
    print(render(sys.argv[1], int(sys.argv[2]), json.loads(sys.argv[3])))
