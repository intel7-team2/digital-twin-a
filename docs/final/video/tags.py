"""Cell ID tags that follow a cell across a clip.

Each tag tracks one coloured cell (OpenCV colour blob, nearest-neighbour from a seed point) and draws a
speech-bubble label above it with Pillow. The cell IDs and pallet slots come from run 16's event_log
(cell.sorted / cell.packed), matched to the footage by time; see SCENE_TAGS in build.py.

render(src, out, ss, dur, tags, notes)  -> writes an mp4 at the source resolution (1280x720)
"""
import subprocess
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_B = r"C:\Windows\Fonts\malgunbd.ttf"
FONT_R = r"C:\Windows\Fonts\malgun.ttf"
LANE = {"A": (52, 211, 153), "B": (96, 165, 250), "C": (251, 191, 36), "?": (148, 163, 184)}
INK = (11, 18, 32)
TOP_SAFE = 120  # source y hidden by the 88 px top caption after the CLEAN crop (38 + 88 / 1.125 ≈ 116)


def _blobs(frame, hue, tol, min_area):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (max(0, hue - tol), 140, 90), (min(179, hue + tol), 255, 255))
    m[:40] = 0
    m[680:] = 0
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    return [(cen[i][0], cen[i][1]) for i in range(1, n) if st[i, 4] >= min_area]


def track(src, ss, dur, tag, fps=30):
    """{frame_index_in_clip: (x, y)} for one tag, from its seed until the blob is lost."""
    cap = cv2.VideoCapture(str(src))
    f0 = int(round((ss) * fps))
    s0 = int(round((tag["seed_t"] - ss) * fps))
    s1 = int(round((min(tag.get("t_end", ss + dur), ss + dur) - ss) * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, f0 + s0)
    pos, last, miss = {}, tag["seed_xy"], 0
    for k in range(s0, s1):
        ok, fr = cap.read()
        if not ok:
            break
        cands = _blobs(fr, tag["hue"], tag.get("tol", 6), tag.get("min_area", 60))
        best = min(cands, key=lambda c: (c[0] - last[0]) ** 2 + (c[1] - last[1]) ** 2, default=None)
        if best is not None and (best[0] - last[0]) ** 2 + (best[1] - last[1]) ** 2 <= tag.get("jump", 45) ** 2:
            last, miss = best, 0
        else:
            miss += 1
            if miss > tag.get("max_miss", 12):
                break
        pos[k] = last
    # light smoothing so the bubble does not jitter with the blob outline
    ks = sorted(pos)
    sm = {}
    for i, k in enumerate(ks):
        w = [pos[j] for j in ks[max(0, i - 3): i + 4]]
        sm[k] = (sum(p[0] for p in w) / len(w), sum(p[1] for p in w) / len(w))
    return sm


def _font(path, size, cache={}):
    if (path, size) not in cache:
        cache[(path, size)] = ImageFont.truetype(path, size)
    return cache[(path, size)]


def bubble(d, x, y, title, sub, color, a=1.0, scale=1.0, below=False):
    """Rounded label with a tail pointing at (x, y)."""
    fb, fr = _font(FONT_B, int(17 * scale)), _font(FONT_R, int(13 * scale))
    tw = max(d.textlength(title, font=fb), d.textlength(sub, font=fr) if sub else 0)
    w, h = tw + 22, (44 if sub else 28) * scale
    gap = 26 * scale
    if not below and y - gap - h < TOP_SAFE:  # would sit under the top caption bar: hang it below the cell
        below = True
    bx, by = x - w / 2, (y + gap) if below else (y - gap - h)
    fill = tuple(color) + (int(235 * a),)
    d.rounded_rectangle([bx, by, bx + w, by + h], radius=8, fill=fill)
    ty = by if below else by + h
    tip = y + 6 if below else y - 6
    d.polygon([(x - 7, ty), (x + 7, ty), (x, tip)], fill=fill)
    d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=fill, outline=(255, 255, 255, int(255 * a)), width=2)
    ink = INK + (int(255 * a),)
    d.text((bx + 11, by + 4 * scale), title, font=fb, fill=ink)
    if sub:
        d.text((bx + 11, by + 25 * scale), sub, font=fr, fill=INK + (int(210 * a),))


def _ease(u):
    u = max(0.0, min(1.0, u))
    return 1 - (1 - u) ** 3


def render(src, out, ss, dur, tags, notes=(), fps=30):
    """tags: dicts with id, lane, seed_t, seed_xy, hue, t_read (ID shown from then; '판독 중' before),
    optional t_show (default seed_t), t_end, sub, sub_read.
    notes: fixed callouts {t0, t1, xy, title, sub, lane, below}."""
    tracks = [track(src, ss, dur, t, fps) for t in tags]
    n = int(round(dur * fps))
    cap = cv2.VideoCapture(str(src))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(ss * fps)))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1280x720",
                          "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                          "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        ok, fr = cap.read()
        if not ok:
            break
        t = ss + k / fps
        img = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)).convert("RGBA")
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for tag, tr in zip(tags, tracks):
            if k not in tr or t < tag.get("t_show", tag["seed_t"]):
                continue
            x, y = tr[k]
            fade_out = 1.0
            last = max(tr)
            if last - k < 8:
                fade_out = (last - k) / 8
            read = t >= tag["t_read"]
            if read:
                u = _ease((t - tag["t_read"]) / 0.35)
                bubble(d, x, y, tag["id"], tag.get("sub_read", f"{tag['lane']} 등급 → {tag['lane']} 레인"),
                       LANE[tag["lane"]], a=fade_out, scale=0.75 + 0.25 * u)
                if t - tag["t_read"] < 0.6:  # read flash ring
                    r = 10 + 40 * (t - tag["t_read"]) / 0.6
                    d.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255, int(255 * (1 - (t - tag["t_read"]) / 0.6))), width=3)
            else:
                u = _ease((t - tag.get("t_show", tag["seed_t"])) / 0.3)
                bubble(d, x, y, "ID ?", tag.get("sub", "판독 전"), LANE["?"], a=u * fade_out)
        for nt in notes:
            if nt["t0"] <= t <= nt["t1"]:
                u = _ease((t - nt["t0"]) / 0.35) * min(1.0, (nt["t1"] - t) / 0.3)
                bubble(d, nt["xy"][0], nt["xy"][1], nt["title"], nt.get("sub"), LANE[nt.get("lane", "?")],
                       a=u, scale=0.8 + 0.2 * u, below=nt.get("below", False))
        img = Image.alpha_composite(img, ov).convert("RGB")
        p.stdin.write(img.tobytes())
    p.stdin.close()
    p.wait()
    return out
