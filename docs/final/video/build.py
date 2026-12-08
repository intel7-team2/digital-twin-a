"""Cut each demo scene with captions, zooms, highlights and cell ID tags, then join them with fades.

py -3 -X utf8 cards.py r16.json      (title / HMI / DB / results cards -> PNG)
py -3 -X utf8 build.py [scene-number ...]   (no args = all scenes + final join)

Footage folder: CELLECT_VIDEOS (default C:\\Users\\user\\Videos\\dtwin, the Drive dtwin-2a/final_submission files).
"""
import os, pathlib, subprocess, sys
import tags

V = pathlib.Path(os.environ.get("CELLECT_VIDEOS", r"C:\Users\user\Videos\dtwin"))
HERE = pathlib.Path(__file__).parent
SEG = HERE / "seg"; SEG.mkdir(exist_ok=True)
TXT = HERE / "txt"; TXT.mkdir(exist_ok=True)
OUT = V / "Cellect2A_demo_v5.mp4"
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
    """n | title / one-line description bar."""
    a = f"alpha='min(1,t/0.4)*min(1,({dur}-t)/0.4)'"
    y0 = "0" if top else "ih-88"
    ty = "8" if top else "h-80"
    return ",".join([
        f"drawbox=x=0:y={y0}:w=iw:h=88:color=0x0b1220@0.78:t=fill",
        f"drawbox=x=32:y={y0}+16:w=56:h=56:color=0x2563eb:t=fill",
        f"drawtext=fontfile='{BOLD}':textfile='{tf(num)}':fontsize=30:fontcolor=white:x=60-tw/2:y={ty}+36-th/2",
        f"drawtext=fontfile='{BOLD}':textfile='{tf(title)}':fontsize=27:fontcolor=white:x=106:y={ty}+6:{a}",
        f"drawtext=fontfile='{REG}':textfile='{tf(sub)}':fontsize=19:fontcolor=0xcbd5e1:x=107:y={ty}+44:{a}",
    ])


def tag(text):
    return (f"drawtext=fontfile='{BOLD}':textfile='{tf(text)}':fontsize=22:fontcolor=white:"
            "box=1:boxcolor=0x1e293b@0.95:boxborderw=8:x=w-tw-32:y=32")


def box(x, y, w, h, t0, t1, label=None, color="0xfacc15", lx=None, ly=None):
    e = f"enable='between(t,{t0},{t1})'"
    s = [f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}@0.95:t=4:{e}"]
    if label:
        lx = x if lx is None else lx
        ly = y - 46 if ly is None else ly
        s.append(f"drawtext=fontfile='{BOLD}':textfile='{tf(label)}':fontsize=24:fontcolor=0x0b1220:box=1:"
                 f"boxcolor={color}@0.95:boxborderw=9:x={lx}:y={ly}:{e}")
    return ",".join(s)


# Factory I/O full screen: drop its toolbar (top 38 px), status bar and the Windows taskbar (below 678), keep 16:9
CLEAN = "crop=1138:640:71:38,scale=1280:720"
# Factory I/O | Brave split screen: drop the Brave tab/address bar + Factory I/O toolbar (top 40) and the taskbar
# (below 696); pad back to 720 with the caption colour instead of cropping the dashboard's sides
BROWSER = "crop=1280:656:0:40,pad=1280:720:0:32:color=0x0b1220"
NORM = "fps=30,format=yuv420p,setsar=1"


def src_path(src):
    p = pathlib.Path(src)
    return p if p.is_absolute() else V / src


def cut(name, src, ss, dur, speed=1.0, pre="", post="", zoom=None):
    """pre: filters on the source frame (original coords); post: filters on the 1280x720 output."""
    f = []
    if pre: f.append(pre)
    if zoom: f.append(f"crop={zoom[2]}:{zoom[3]}:{zoom[0]}:{zoom[1]},scale=1280:720:flags=lanczos")
    if speed != 1: f.append(f"setpts=PTS/{speed}")
    f.append(NORM)
    if post: f.append(post)
    out = SEG / f"{name}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(ss), "-t", str(dur * speed), "-i", str(src_path(src)),
           "-vf", ",".join(f), "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-r", "30", str(out)]
    subprocess.run(cmd, check=True)
    return out


def still(name, png, dur, post=""):
    out = SEG / f"{name}.mp4"
    vf = f"scale=1280:720,{NORM}" + (f",{post}" if post else "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", str(dur), "-i", str(HERE / png), "-vf", vf,
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-r", "30", str(out)], check=True)
    return out


SCENES = {}
def scene(fn): SCENES[len(SCENES) + 1] = fn; return fn


@scene
def s01(): return still("01_title", "title.png", 9.5)

@scene
def s02():  # birdseye overview with zone labels
    d = 14
    pre = ",".join([
        box(250, 105, 210, 485, 1.5, d, "검사 T1–T4", lx=250, ly=60),
        box(636, 118, 222, 312, 3.5, d, "A/B/C 포장 레인", lx=636, ly=73),
        box(940, 408, 170, 128, 5.5, d, "재검 RT", lx=940, ly=363),
    ])
    return cut("02_overview", "birdseye.mp4", 0, d, pre=pre + "," + CLEAN, post=caption(
        "1", "전체 라인", "셀 투입 → 검사 4대 → ID 판독·등급 분기 → 3개 레인 포장 → 출고까지, Factory I/O로 만든 2A 가상 라인", d))

@scene
def s03():
    d = 12
    return cut("03_test", "beginning.mp4", 4, d, pre=CLEAN, post=caption(
        "2", "OCV · IR 검사", "로봇이 셀을 검사기 4대에 넣어 전압(OCV)과 내부저항(IR)을 측정, 결과는 셀 ID와 함께 DB에 저장", d, top=True))

# Cell IDs below are run 16 events matched to the footage by time (event_log, 12/7 KST):
#   sorter_ABC_01_cut 0 s ~ 22:02:07.6  -> 1221 sorted B 22:01:54, 1170 sorted C 22:01:57 (after a retest),
#                                           1226 sorted C 22:02:28 (vision pass at 21 s), 1230 sorted C 22:02:35
#   pp_line_02 0 s ~ 21:49:07.5         -> 1043 sorted C 21:49:02, packed C-21 slot 1 at 21:49:47 (39.7 s);
#                                           1040 packed C-20 slot 4 at 21:49:36 (29 s)

@scene
def s04():  # sorter: vision gate + ID tags that follow each cell into its lane
    d = 18
    src = tags.render(V / "sorter_ABC_01_cut.mp4", SEG / "src_sort_tagged.mp4", 0, 27, [
        dict(id="R0016-001221", lane="B", seed_t=0, seed_xy=(818, 266), hue=94, t_read=0, t_show=0.2),
        dict(id="R0016-001170", lane="C", seed_t=0, seed_xy=(751, 306), hue=94, t_read=0, t_show=0.2,
             sub_read="재검 합격 · C 레인"),
        dict(id="R0016-001226", lane="C", seed_t=15.5, seed_xy=(250, 655), hue=42, t_read=20.8, min_area=150),
        dict(id="R0016-001230", lane="C", seed_t=22.2, seed_xy=(250, 660), hue=42, t_read=27.6, min_area=150),
    ])
    pre = box(378, 362, 108, 210, 0, 27, "비전 ID 판독", color="0xef4444", lx=330, ly=318)
    return cut("04_sort", src, 0, d, speed=1.5, pre=pre + "," + CLEAN, post=caption(
        "3", "ID 판독 · 등급 분기", "비전 게이트가 셀 ID를 읽으면, 그 셀의 검사 등급에 맞춰 A·B·C 레인으로 보냄", d, top=True) + "," + tag("×1.5"))

@scene
def s05():  # pick & place: the same ID tag rides the cell onto a numbered pallet slot
    d, hold = 14, 2.2
    src = tags.render(V / "pp_line_02.mp4", SEG / "src_pack_tagged.mp4", 14, 28, [
        dict(id="R0016-001043", lane="C", seed_t=16.2, seed_xy=(1245, 600), hue=94, t_read=16.2, min_area=150,
             jump=60, max_miss=20, sub_read="C 등급 · C 레인"),
    ], notes=[
        dict(t0=29.2, t1=33, xy=(668, 305), title="팔레트 C-20 · 4/4 완료", sub="R0016-001040 → 4번 칸", lane="C", below=True),
        dict(t0=39.8, t1=99, xy=(660, 305), title="팔레트 C-21 · 1번 칸", sub="R0016-001043 적재 → DB 기록", lane="A", below=True),
    ])
    return cut("05_pack", src, 0, d, speed=2, pre=CLEAN,
               post=f"tpad=stop_mode=clone:stop_duration={hold}," + caption(
                   "4", "팔레트 적재 · 셀 ID 기록", "갠트리가 같은 등급 셀 4개를 한 팔레트에 담고, 어떤 셀이 몇 번 칸에 놓였는지 DB에 남김",
                   d + hold, top=True) + "," + tag("×2"))

@scene
def s06():  # rework: RT in birdseye (before the 0:45 desktop flicker), then follow one cell to the pack line
    a = cut("06a_rework", "NG_rework_02.mp4", 0, 4, speed=2,
            pre=box(1000, 372, 215, 205, 0, 8, "재검 RT", lx=1000, ly=327) + "," + CLEAN,
            post=caption("5", "재검 · 본선 복귀", "판정이 애매한 셀은 재검기(RT)에서 다시 측정한 뒤 본선으로 돌아감", 4, top=True) + "," + tag("×2"))
    # the cell under the mouse cursor at 62 s: R0016-001150 (T1 NG 21:56:15 -> RT A 21:57:29 -> vision A lane
    # 22:00:21 = 63.3 s -> pallet A-24 slot 3 22:00:39 = 81 s; clip 0 s ~ 21:59:17.9). Tracked through the camera moves.
    hold = 2.2
    src = tags.render(V / "NG_rework_02.mp4", SEG / "src_rework2_tagged.mp4", 59, 24, [
        dict(id="R0016-001150", lane="A", seed_t=61.5, seed_xy=(600, 232), hue=95, t_read=61.5, min_area=60,
             jump=35, max_miss=15, sub_read="재검 합격 A 등급 → A 레인"),
    ], notes=[
        dict(t0=81.2, t1=99, xy=(570, 300), title="팔레트 A-24 · 3번 칸", sub="재검 셀 R0016-001150 적재 → DB 기록", lane="A", below=True),
    ])
    b = cut("06b_track", src, 0, 12, speed=2, pre=CLEAN,
            post=f"tpad=stop_mode=clone:stop_duration={hold}," + caption(
                "5", "재검 셀 추적", "1차 NG → 재검 A 등급 셀 R0016-001150이 ID 판독 → A 레인 → 팔레트 적재까지", 12 + hold, top=True)
                 + "," + tag("×2"))
    return [a, b]

@scene
def s07():  # Grafana live: fast, real-time pallet out + Kit, fast
    src = "2026-12-07 22-28-47.mp4"
    cap = lambda d: caption("6", "실시간 관제 (Grafana)", "팔레트가 출고되는 순간 DB에 기록되고, 화면의 '완료 Kit' 수가 올라감 (10초 주기 갱신)", d, top=True)
    a = cut("07a_live", src, 60, 10, speed=4, pre=BROWSER, post=cap(10) + "," + tag("×4"))
    b = cut("07b_live", src, 100, 7, speed=3,
            pre=",".join([box(486, 588, 130, 70, 1, 8.3, "팔레트 출고", lx=470, ly=542),
                          box(804, 108, 154, 56, 13.9, 21, "완료 Kit 95 → 96", lx=804, ly=170), BROWSER]),
            post="tpad=stop_mode=clone:stop_duration=1.5," + cap(8.5) + "," + tag("×3"))
    return [a, b]

@scene
def s08():  # SCADA screens
    d = 15
    return cut("08_scada", "2026-12-07 22-39-03.mp4", 0, d, pre=BROWSER, post=caption(
        "7", "관제 화면", "회차 요약 → 공정 평면도 → 품질·설비 분석, 모든 화면이 같은 공용 DB를 조회", d))

@scene
def s09(): return still("09_hmi", "hmi.png", 7)

@scene
def s10():  # alarm, banner boxed
    src = "2026-12-07 22-47-13.mp4"
    return cut("10_alarm", src, 0, 21,
               pre=box(647, 108, 420, 40, 9, 21, "알람 20 · 22:47:20 발생 → 22:47:27 해제", "0xef4444", lx=647, ly=156) + "," + BROWSER,
               post=caption("9", "비정상: 통신 끊김", "Factory I/O 연결이 끊기면 브리지가 알람 20을 띄우고 출력을 멈춤 · 발생·해제 시각을 DB에 기록", 21))

@scene
def s11(): return still("11_db", "db.png", 11.5)

@scene
def s12(): return [still("12a_results", "results.png", 11), still("12b_issues", "issues.png", 14)]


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
    only = [int(a) for a in sys.argv[1:]]
    if not only:
        for f in SEG.glob("*.mp4"): f.unlink()
    parts = []
    for k in SCENES:
        if only and k not in only:
            continue
        r = SCENES[k](); print("scene", k, "ok")
        parts += r if isinstance(r, list) else [r]
    if not only:
        join(parts)
