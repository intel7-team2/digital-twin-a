"""Cut each demo scene with captions, zooms and highlights, then join them with fades.

py -3 -X utf8 build.py [scene-number ...]   (no args = all scenes + final join)
"""
import pathlib, subprocess, sys

V = pathlib.Path(r"C:\Users\yehyu\Videos")
HERE = pathlib.Path(__file__).parent
SEG = HERE / "seg"; SEG.mkdir(exist_ok=True)
TXT = HERE / "txt"; TXT.mkdir(exist_ok=True)
OUT = V / "Cellect2A_demo_v2.mp4"
BOLD = "C\\:/Windows/Fonts/malgunbd.ttf"
REG = "C\\:/Windows/Fonts/malgun.ttf"
FADE = 0.6
_n = 0


def tf(text):
    """drawtext textfile path (avoids escaping Korean / punctuation)."""
    global _n
    _n += 1
    p = TXT / f"t{_n}.txt"; p.write_text(text, encoding="utf-8")
    return str(p).replace("\\", "/").replace(":", "\\:")


def caption(num, title, sub, dur, top=False):
    a = f"alpha='min(1,t/0.4)*min(1,({dur}-t)/0.4)'"
    y0 = "0" if top else "ih-88"
    ty = "8" if top else "h-80"
    return ",".join([
        f"drawbox=x=0:y={y0}:w=iw:h=88:color=0x0b1220@0.72:t=fill",
        f"drawbox=x=32:y={y0}+16:w=56:h=56:color=0x2563eb:t=fill",
        f"drawtext=fontfile='{BOLD}':textfile='{tf(num)}':fontsize=30:fontcolor=white:x=60-tw/2:y={ty}+36-th/2",
        f"drawtext=fontfile='{BOLD}':textfile='{tf(title)}':fontsize=27:fontcolor=white:x=106:y={ty}+6:{a}",
        f"drawtext=fontfile='{REG}':textfile='{tf(sub)}':fontsize=19:fontcolor=0xcbd5e1:x=107:y={ty}+44:{a}",
    ])


def tag(text):
    return (f"drawtext=fontfile='{BOLD}':textfile='{tf(text)}':fontsize=22:fontcolor=white:"
            "box=1:boxcolor=0x0b1220@0.75:boxborderw=10:x=w-tw-28:y=24")


def box(x, y, w, h, t0, t1, label=None, color="0xfacc15", lx=None, ly=None):
    e = f"enable='between(t,{t0},{t1})'"
    s = [f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}@0.95:t=4:{e}"]
    if label:
        lx = x if lx is None else lx
        ly = y - 46 if ly is None else ly
        s.append(f"drawtext=fontfile='{BOLD}':textfile='{tf(label)}':fontsize=24:fontcolor=0x0b1220:box=1:"
                 f"boxcolor={color}@0.95:boxborderw=9:x={lx}:y={ly}:{e}")
    return ",".join(s)


# crop the Factory I/O toolbar (top ~32 px) and the Windows taskbar (bottom ~30 px), keep 16:9
CLEAN = "crop=1170:658:55:32,scale=1280:720"
NORM = "fps=30,format=yuv420p,setsar=1"


def cut(name, src, ss, dur, speed=1.0, pre="", post="", zoom=None):
    """pre: filters on the source frame (original coords); post: filters on the 1280x720 output."""
    f = []
    if pre: f.append(pre)
    if zoom: f.append(f"crop={zoom[2]}:{zoom[3]}:{zoom[0]}:{zoom[1]},scale=1280:720:flags=lanczos")
    if speed != 1: f.append(f"setpts=PTS/{speed}")
    f.append(NORM)
    if post: f.append(post)
    out = SEG / f"{name}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(ss), "-t", str(dur * speed), "-i", str(V / src),
           "-vf", ",".join(f), "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-r", "30", str(out)]
    subprocess.run(cmd, check=True)
    return out


def still(name, png, dur, post=""):
    out = SEG / f"{name}.mp4"
    vf = f"scale=1280:720,{NORM}" + (f",{post}" if post else "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", str(dur), "-i", str(HERE / png), "-vf", vf,
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-r", "30", str(out)], check=True)
    return out


def zp(dur, z=1.12):
    """slow centre push-in on an already 1280x720 stream."""
    fr = int(dur * 30)
    return (f"scale=2560:1440,zoompan=z='1+({z}-1)*on/{fr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"s=1280x720:fps=30")


SCENES = {}
def scene(fn): SCENES[len(SCENES) + 1] = fn; return fn


@scene
def s01(): return still("01_title", "title.png", 5)

@scene
def s02():  # birdseye overview with zone labels
    d = 14
    pre = ",".join([
        box(250, 105, 210, 485, 1.5, d, "검사 T1–T4", lx=250, ly=60),
        box(636, 118, 222, 312, 3.5, d, "A/B/C 포장 레인", lx=636, ly=73),
        box(940, 408, 170, 128, 5.5, d, "재검 RT", lx=940, ly=363),
    ])
    return cut("02_overview", "birdseye.mp4", 0, d, pre=pre + "," + CLEAN,
               post=caption("1", "전체 라인", "투입 → 검사 4대 → 분류 → 3레인 포장 → 출고 · Factory I/O 가상 라인", d))

@scene
def s03():  # testers, no zoom
    d = 12
    return cut("03_test", "beginning.mp4", 4, d, pre=CLEAN, post=caption(
        "2", "OCV · IR 검사", "로봇이 셀을 검사기 4대에 넣고 측정 → 측정값과 판정은 브리지를 거쳐 DB에 기록", d, top=True))

@scene
def s04():  # sorter with the vision gate in red
    d = 18
    pre = box(378, 362, 108, 210, 0, d * 1.5, "비전 ID 판독", color="0xef4444", lx=330, ly=318)
    return cut("04_sort", "sorter_ABC_01_cut.mp4", 0, d, speed=1.5, pre=pre + "," + CLEAN, post=tag("×1.5") + "," + caption(
        "3", "ID 판독 · 등급 분류", "비전이 셀 ID를 읽고 판정 등급대로 A / B / C 피벗이 레인으로 밀어 넣음", d, top=True))

@scene
def s05():  # pack: settled camera only
    d = 14
    return cut("05_pack", "pp_line_02.mp4", 14, d, speed=2, pre=CLEAN, post=tag("×2") + "," + caption(
        "4", "4셀 팔레트 포장", "레인마다 갠트리가 같은 등급 셀 4개를 팔레트에 적재 → 출고 컨베이어", d, top=True))

@scene
def s06():  # rework: RT in birdseye (before the 0:45 desktop flicker), then follow one cell to the pack line
    a = cut("06a_rework", "NG_rework_02.mp4", 0, 4, speed=2,
            pre=box(1000, 372, 215, 205, 0, 8, "재검 RT", lx=1000, ly=327) + "," + CLEAN,
            post=tag("×2") + "," + caption("5", "재검 · 복귀", "재검 대상 셀은 RT에서 재측정 후 본선으로 복귀", 4, top=True))
    b = cut("06b_track", "NG_rework_02.mp4", 59, 12, speed=2, pre=CLEAN,
            post=tag("×2") + "," + caption("5", "셀 추적", "컨베이어 → 비전 판독 → 등급 레인 → 포장 갠트리", 12, top=True))
    return [a, b]

@scene
def s07():  # Grafana live: fast, real-time pallet out + Kit, fast
    src = "2026-12-07 22-28-47.mp4"
    cap = lambda d: caption("6", "DB → Grafana 실시간 관제", "팔레트가 출고되면 DB에 기록되고 '완료 Kit'가 올라감 (10초 갱신)", d, top=True)
    a = cut("07a_live", src, 60, 10, speed=4, post=tag("×4") + "," + cap(10))
    b = cut("07b_live", src, 100, 21,
            pre=",".join([box(486, 588, 130, 70, 1, 8.3, "팔레트 출고", lx=470, ly=542),
                          box(804, 108, 154, 56, 13.9, 21, "완료 Kit 95 → 96", lx=804, ly=170)]),
            post=tag("실시간") + "," + cap(21))
    return [a, b]

@scene
def s08():  # SCADA screens, full frame (no upscale)
    d = 15
    return cut("08_scada", "2026-12-07 22-39-03.mp4", 0, d, post=caption(
        "7", "관제 화면", "회차 총괄 → 공정 평면도 → 품질·설비 분석 · 모두 공용 DB 조회", d))

@scene
def s09(): return still("09_hmi", "hmi.png", 7)

@scene
def s10():  # alarm, full frame, banner boxed
    src = "2026-12-07 22-47-13.mp4"
    return cut("10_alarm", src, 0, 21,
               post=box(647, 108, 420, 40, 9, 21, "알람 20 · 22:47:20 발생 → 22:47:27 해제", "0xef4444", lx=647, ly=156) + "," + caption(
                   "9", "비정상: 통신 끊김", "Factory I/O 연결을 끊으면 브리지가 알람 20을 발생시키고 출력 정지 · DB에 발생·해제 기록", 21))

@scene
def s11(): return still("11_results", "results.png", 12)


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout)


def join(parts):
    ins, fc, last, t = [], [], "0:v", 0.0
    for i, p in enumerate(parts):
        ins += ["-i", str(p)]
    t = dur(parts[0])
    for i in range(1, len(parts)):
        off = t - FADE
        lab = f"x{i}"
        fc.append(f"[{last}][{i}:v]xfade=transition=fade:duration={FADE}:offset={off:.3f}[{lab}]")
        last, t = lab, off + dur(parts[i])
    fc.append(f"[{last}]fade=t=in:st=0:d=0.5,fade=t=out:st={t - 0.7:.3f}:d=0.7[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]",
                    "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(OUT)], check=True)
    print(OUT, f"{t:.1f}s")


if __name__ == "__main__":
    for f in SEG.glob("*.mp4"): f.unlink()
    parts = []
    for k in SCENES:
        r = SCENES[k](); print("scene", k, "ok")
        parts += r if isinstance(r, list) else [r]
    join(parts)
