import subprocess, pathlib
V = pathlib.Path(r"C:\Users\yehyu\Videos")
D = pathlib.Path(r"C:\Users\yehyu\dev\digital-twin-a\docs\final\deck\media"); D.mkdir(parents=True, exist_ok=True)
CLEAN = "crop=1170:658:55:32,scale=1280:720"
BOLD = "C\:/Windows/Fonts/malgunbd.ttf"
def box(x, y, w, h, color, t0=0, t1=999):
    return f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}@0.95:t=5:enable='between(t,{t0},{t1})'"
def mk(name, src, ss, dur, speed=1, vf=CLEAN):
    f = [vf] if vf else []
    if speed != 1: f.append(f"setpts=PTS/{speed}")
    f.append("fps=30,format=yuv420p")
    out = D / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(ss), "-t", str(dur * speed), "-i", str(V / src), "-vf", ",".join(f),
                    "-an", "-c:v", "libx264", "-crf", "27", "-preset", "medium", "-movflags", "+faststart", str(out)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(min(dur - 0.5, 3)), "-i", str(out), "-frames:v", "1", "-q:v", "4", str(D / f"{name}.jpg")], check=True)
    print(name, out.stat().st_size // 1024, "KB")
mk("plc_monitor", "2026-12-07 22-20-44.mp4", 20, 14, vf="")
mk("sorter", "sorter_ABC_01_cut.mp4", 0, 18, 1.5, vf=box(378, 362, 108, 210, "0xef4444") + "," + CLEAN)
mk("pack", "pp_line_02.mp4", 14, 14, 2)
mk("rework_track", "NG_rework_02.mp4", 59, 12, 2)
mk("rt_birdseye", "NG_rework_02.mp4", 0, 8, 2, vf=box(1000, 372, 215, 205, "0xfacc15") + "," + CLEAN)
mk("grafana_live", "2026-12-07 22-28-47.mp4", 100, 21, vf=box(486, 588, 130, 70, "0xfacc15", 1, 8.3) + "," + box(804, 108, 154, 56, "0xfacc15", 13.9, 21))
mk("scada_tour", "2026-12-07 22-39-03.mp4", 0, 15, vf="")
mk("alarm", "2026-12-07 22-47-13.mp4", 0, 21, vf=box(647, 108, 420, 40, "0xef4444", 9, 21))
