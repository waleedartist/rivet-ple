"""General project survey. Run in the offline task container."""
import re, sys, json
from pathlib import Path
from PIL import Image, ImageOps


def inspect_image(im):
    gray = im.convert('L')
    mask = gray.point([255 if x < 160 else 0 for x in range(256)])
    bounds = mask.getbbox()
    cells = mask.resize((12, 8), Image.Resampling.BOX)
    ink = mask.histogram()[255]
    return dict(size=im.size, ink=ink, bounds=bounds,
                map=[''.join(' .:+#'[min(4, (cells.getpixel((x,y))+2)//5)]
                             for x in range(12)) for y in range(8)])


def survey(root):
    data = dict(images={}, documents={}, errors={})
    files = [p for p in root.rglob('*') if p.is_file() and p.resolve().is_relative_to(root)
             and p.relative_to(root).parts[0] not in ('output','outputs')]
    for path in sorted(files,key=lambda p:(p.name!='task.md',str(p))):
        key = str(path.relative_to(root))
        try:
            ext = path.suffix.lower()
            if ext in ('.png','.jpg','.jpeg','.tif','.bmp'):
                with Image.open(path) as im:
                    data['images'][key] = inspect_image(im)
            elif ext == '.pdf':
                import fitz
                with fitz.open(path) as pdf:
                    data['documents'][key] = pdf[0].get_text()[:1300]
            elif ext in ('.md','.txt','.csv'):
                data['documents'][key] = path.read_text(errors='replace')[:150000]
        except Exception as exc:
            data['errors'][key] = str(exc)[:120]
    return data


if __name__ == '__main__':
    Path(sys.argv[2]).write_text(json.dumps(survey(Path(sys.argv[1]).resolve())))
