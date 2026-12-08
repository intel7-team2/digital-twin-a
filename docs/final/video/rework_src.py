"""Tagged rework clip for the deck: one retested cell from the RT exit back up the return belt.

py -3 -X utf8 rework_src.py   -> seg/src_rework_tagged.mp4 and ../deck/media/rework_tagged_src.mp4
1x, no caption or speed tag, Factory I/O toolbar and Windows taskbar cropped (1138x640 -> 1280x720).

R0016-001160 (run 16 event_log, KST): T3 NG 21:56:58 -> NG exit 21:57:47 -> RT 21:58:34 (B, 3640 mV, 39 mOhm)
-> vision B lane 22:01:26 -> pallet B-25 slot 3 22:01:53.
Clip clocks from the Drive file times (recording end - duration), the same anchoring that matched the sorter
and pack clips: NG_rework_01 0 s ~ 21:58:03.7, so the RT discharge at 21:58:34 is ~30.3 s and the blue cell
appears on the RT exit belt at ~29.5 s. NG_rework_02 starts 74 s later (8 s gap) with the same camera; the
cell is at the bottom-left corner then climbs the return belt. The tag stops at 18.5 s of clip 2, where a
second cell 17 px behind would make the tracker jump; the vision gate is reached after the camera moves.
"""
import pathlib, shutil, subprocess, os
import tags

V = pathlib.Path(os.environ.get("CELLECT_VIDEOS", r"C:\Users\user\Videos\dtwin"))
HERE = pathlib.Path(__file__).parent
SEG = HERE / "seg"; SEG.mkdir(exist_ok=True)
OUT = SEG / "src_rework_tagged.mp4"
DECK = HERE.parent / "deck" / "media" / "rework_tagged_src.mp4"
ID = "R0016-001160"
CROP = "crop=1138:640:71:38,scale=1280:720:flags=lanczos,fps=30,format=yuv420p,setsar=1"

a = tags.render(V / "NG_rework_01.mp4", SEG / "_rw_a.mp4", 33, 33.2, [
    dict(id=ID, lane="B", seed_t=33, seed_xy=(1022, 632), hue=95, t_read=33, min_area=100, jump=14, max_miss=20,
         sub_read="재검 합격 B 등급 · 본선 복귀"),
], notes=[
    dict(t0=33.3, t1=38.5, xy=(1085, 560), title="RT 재측정 · 21:58:34", sub="3640 mV · 39 mΩ → B 등급 (1차 T3 NG)", lane="B"),
])
b = tags.render(V / "NG_rework_02.mp4", SEG / "_rw_b.mp4", 0, 21, [
    dict(id=ID, lane="B", seed_t=0, seed_xy=(178, 610), hue=94, t_end=18.5, t_read=0, min_area=100, jump=10,
         max_miss=10, sub_read="재검 합격 B 등급 · 본선 복귀"),
], notes=[
    dict(t0=18.4, t1=21, xy=(255, 300), title=f"{ID} → 비전 판독 B 레인", sub="22:01:53 팔레트 B-25 · 3번 칸 적재", lane="A"),
])
fc = (f"[0:v]{CROP}[a];[1:v]{CROP}[b];"
      f"[a][b]xfade=transition=fade:duration=0.4:offset={33.2 - 0.4}[v]")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-i", str(b), "-filter_complex", fc, "-map", "[v]",
                "-an", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(OUT)], check=True)
a.unlink(); b.unlink()
DECK.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(OUT, DECK)
print(OUT, "\n", DECK)
