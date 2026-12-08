"""Bundle deck_final.html into one self-contained file: every media/ and img/ reference becomes a data: URI.

py -3 -X utf8 docs/final/deck/bundle.py   ->  docs/final/deck/deck_final_single.html

Web fonts still load from Google Fonts when online; offline the deck falls back to Malgun Gothic.
"""
import base64, mimetypes, pathlib, re

HERE = pathlib.Path(__file__).parent
SRC = HERE / "deck_final.html"
OUT = HERE / "deck_final_single.html"
TYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml"}

html = SRC.read_text(encoding="utf-8")
cache = {}
missing = set()  # optional assets not on disk yet (e.g. img/line_decor.jpg); the page hides them via onerror


def inline(m):
    attr, path = m.group(1), m.group(2)
    if path not in cache:
        f = HERE / path
        if not f.exists():
            missing.add(path)
            return m.group(0)
        mime = TYPES.get(f.suffix.lower()) or mimetypes.guess_type(f.name)[0]
        cache[path] = f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()
    return f'{attr}="{cache[path]}"'


out = re.sub(r'\b(src|poster)="((?:media|img)/[^"]+)"', inline, html)
left = re.findall(r'\b(?:src|poster)="((?:media|img)/[^"]+)"', out)
left = [p for p in left if p not in missing]
assert not left, left
if missing:
    print("skipped (file missing):", ", ".join(sorted(missing)))
OUT.write_text(out, encoding="utf-8")
print(f"{len(cache)} files inlined -> {OUT.name} ({OUT.stat().st_size / 1e6:.1f} MB)")
