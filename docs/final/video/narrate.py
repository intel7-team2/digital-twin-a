"""Korean voice-over + burned-in subtitles on top of the built demo video.

py -3 -X utf8 narrate.py   (after build.py)  -> Cellect2A_demo_v8.mp4 + .srt next to it
TTS: edge-tts (Microsoft neural voice), set up like the MANUX demo: SunHi at +4%, a spoken form for English
terms, outlined subtitles without a box, and bgm.py (generated ambient bed) ducked under the voice. Each sentence is one voice clip and one subtitle cue; a scene's sentences
play back to back from the scene start. A scene whose speech would run past its end is re-spoken faster.
"""
import asyncio, hashlib, os, pathlib, subprocess, sys
import edge_tts

V = pathlib.Path(os.environ.get("CELLECT_VIDEOS", r"C:\Users\user\Videos\dtwin"))
HERE = pathlib.Path(__file__).parent
SEG = HERE / "seg"
TTS = HERE / "tts"; TTS.mkdir(exist_ok=True)
SRC = V / "Cellect2A_demo_v5.mp4"
OUT = V / "Cellect2A_demo_v8.mp4"
VOICE = os.environ.get("CELLECT_VOICE", "ko-KR-SunHiNeural")
FADE, LEAD, GAP, TAIL = 0.6, 0.5, 0.25, 0.4

SAY = [  # spoken form for terms the Korean voice reads awkwardly (order matters); subtitles keep the written form
    ("2A, C, 2B가", "이에이, 씨, 이비가"), ("2A 팀", "이에이 팀"), ("GP-Pro EX", "지피 프로 이엑스"),
    ("Factory I/O", "팩토리 아이오"), ("Grafana", "그라파나"), ("HMI", "에이치엠아이"), ("ID", "아이디"),
    ("DB", "디비"), ("NG", "엔지"), ("Kit", "키트"), ("A, B, C 레인", "에이, 비, 씨 레인"), ("A 등급", "에이 등급"),
    ("A 레인", "에이 레인"), ("B 레인", "비 레인"), ("1차", "일차"), ("3번 칸", "삼번 칸"),
    ("95에서 96으로", "구십오에서 구십육으로"), ("89분", "팔십구 분"), ("473개", "사백칠십삼 개"),
]


def spoken(s):
    for a, b in SAY:
        s = s.replace(a, b)
    return s


# segment order exactly as build.py joins them
ORDER = ["01_title", "02_overview", "03_test", "04_sort", "05_pack", "06a_rework", "06b_track", "07a_live", "07b_live",
         "08_scada", "09_hmi", "10_alarm", "11_db", "12a_results", "12b_issues"]

# (first segment, last segment, sentences)
SCRIPT = [
    ("01_title", "01_title", ["안녕하세요, 2A 팀 셀렉트입니다.", "배터리 셀 전공정 디지털 트윈 시연입니다."]),
    ("02_overview", "02_overview", ["투입된 셀은 검사기 네 대를 거친 뒤,", "ID 판독과 등급 분기를 지나 세 개 레인에서 포장되어 출고됩니다."]),
    ("03_test", "03_test", ["로봇이 셀을 검사기에 넣고 전압과 내부저항을 측정합니다.", "결과는 셀 ID와 함께 DB에 저장됩니다."]),
    ("04_sort", "04_sort", ["비전 게이트가 셀 ID를 읽으면,", "검사 등급에 따라 A, B, C 레인으로 보냅니다.",
                            "화면의 ID는 실제 DB 기록과 시각을 맞춘 값입니다."]),
    ("05_pack", "05_pack", ["갠트리가 같은 등급 셀 네 개를 한 팔레트에 담습니다.", "어느 셀이 몇 번 칸에 놓였는지도 DB에 남습니다."]),
    ("06a_rework", "06b_track", ["판정이 애매한 셀은 재검기에서 다시 측정합니다.", "이 셀은 1차 검사에서 NG였지만, 재검에서 A 등급을 받아",
                                 "A 레인 팔레트 3번 칸에 적재됐습니다."]),
    ("07a_live", "07b_live", ["Grafana 관제 화면입니다.", "팔레트가 출고되면 바로 DB에 기록되고,", "완료 Kit 수가 95에서 96으로 올라갑니다."]),
    ("08_scada", "08_scada", ["관제 화면은 회차 요약, 공정 평면도, 품질과 설비 분석으로 구성되고,", "모두 같은 공용 DB를 조회합니다."]),
    ("09_hmi", "09_hmi", ["HMI는 GP-Pro EX로 운전 화면 여덟 개를 작화했습니다."]),
    ("10_alarm", "10_alarm", ["비정상 상황으로 통신 끊김을 시험했습니다.", "Factory I/O 연결이 끊기면 브리지가 알람을 띄우고 출력을 멈춥니다.",
                              "발생과 해제 시각은 DB에 기록됩니다."]),
    ("11_db", "11_db", ["DB는 오라클 클라우드에서 상시 운영되고,", "2A, C, 2B가 셀 ID 하나로 같은 DB를 씁니다."]),
    ("12a_results", "12a_results", ["89분 연속 운전에서 셀 473개를 검사했고,", "적재된 셀은 모두 검사 기록과 이어집니다."]),
    ("12b_issues", "12b_issues", ["검증 기준 다섯 개 중 두 개 달성, 두 개 조정, 하나는 미달입니다.", "남은 네 가지를 고친 뒤 같은 쿼리로 다시 판정하겠습니다.", "감사합니다."]),
]


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout)


def timeline():
    start, t = {}, 0.0
    for i, k in enumerate(ORDER):
        start[k] = t
        t += dur(SEG / f"{k}.mp4") - FADE
    end = {k: start[k] + dur(SEG / f"{k}.mp4") - (FADE if i < len(ORDER) - 1 else 0.7) for i, k in enumerate(ORDER)}
    return start, end


async def speak(text, path, rate):
    await edge_tts.Communicate(text, VOICE, rate=f"{rate:+d}%").save(str(path))


def clips(block, sents, rate):
    out = []
    for j, s in enumerate(sents):
        say = spoken(s)
        p = TTS / f"{block}_{j}_{rate}_{hashlib.md5((VOICE + say).encode()).hexdigest()[:8]}.mp3"
        if not p.exists():
            asyncio.run(speak(say, p, rate))
        out.append((s, p, dur(p)))
    return out


def ts(t, sep):
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h:02d}:{m:02d}:{t % 60:06.3f}".replace(".", sep) if sep == "," else f"{h}:{m:02d}:{t % 60:05.2f}"


def main():
    start, end = timeline()
    cues = []  # (t0, t1, text, mp3)
    for a, b, sents in SCRIPT:
        t0, room = start[a] + LEAD, end[b] - start[a] - LEAD - TAIL
        for rate in (4, 10, 15, 20):
            cs = clips(a, sents, rate)
            need = sum(c[2] for c in cs) + GAP * (len(cs) - 1)
            if need <= room:
                break
        print(f"{a:12s} rate {rate:+d}%  speech {need:5.1f}s / room {room:5.1f}s" + ("  OVER" if need > room else ""))
        t = t0
        for s, p, d in cs:
            cues.append((t, t + d, s, p)); t += d + GAP

    srt = "".join(f"{i}\n{ts(c[0], ',')} --> {ts(c[1] + 0.15, ',')}\n{c[2]}\n\n" for i, c in enumerate(cues, 1))
    OUT.with_suffix(".srt").write_text(srt, encoding="utf-8")
    ass = HERE / "subs.ass"
    ass.write_text("""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Malgun Gothic,30,&H00F1F5F4,&H00F1F5F4,&H00141007,&H99141007,1,0,0,0,100,100,0,0,1,0,0,2,40,40,18,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "".join(f"Dialogue: 0,{ts(c[0], '.')},{ts(c[1] + 0.15, '.')},Default,,0,0,0,,{c[2]}\n" for c in cues),
                   encoding="utf-8-sig")

    ins, fl = ["-i", str(SRC)], []
    for i, c in enumerate(cues, 1):
        ins += ["-i", str(c[3])]
        ms = int(c[0] * 1000)
        fl.append(f"[{i}:a]aresample=48000,adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(1, len(cues) + 1))
    bgm = TTS / "bgm.wav"
    subprocess.run([sys.executable, str(HERE / "bgm.py"), str(bgm), f"{dur(SRC) + 1:.1f}"], check=True)
    ins += ["-i", str(bgm)]
    fl.append(f"{mix}amix=inputs={len(cues)}:normalize=0,volume=1.3,apad,asplit[n1][n2]")
    fl.append(f"[{len(cues) + 1}:a]volume=0.32[m];[m][n1]sidechaincompress=threshold=0.03:ratio=8:attack=40:release=600[duck]")
    fl.append("[n2][duck]amix=inputs=2:normalize=0,alimiter=limit=0.95[aud]")
    fl.append("[0:v]scale=1152:648:flags=lanczos,pad=1280:720:64:0:color=0x0b1220,subtitles=subs.ass[v]")  # picture on top, subtitles in their own band
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fl), "-map", "[v]", "-map", "[aud]",
                    "-shortest", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(OUT)], check=True, cwd=HERE)
    print(OUT, f"{dur(OUT):.1f}s", len(cues), "cues")


if __name__ == "__main__":
    main()
