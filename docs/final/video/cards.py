"""Render 1280x720 card PNGs (title, HMI, results, end) from HTML with headless Edge."""
import pathlib, subprocess, sys

HERE = pathlib.Path(__file__).parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HMI = pathlib.Path(r"C:\Users\yehyu\dev\digital-twin-a\docs\hmi\gp-pro-ex\2A-HMI-gray")

BASE = """<!doctype html><meta charset="utf-8"><style>
@font-face{font-family:K;src:local('Malgun Gothic')}
*{margin:0;box-sizing:border-box}
html,body{width:1280px;height:720px;overflow:hidden}
body{font-family:'Malgun Gothic','Noto Sans KR',sans-serif;background:#0b1220;color:#e5e7eb;
     background-image:radial-gradient(circle at 85% 10%,#1e3a8a55,transparent 45%),radial-gradient(circle at 0% 100%,#0f766e33,transparent 40%)}
.wrap{padding:72px 88px;height:100%;display:flex;flex-direction:column}
.kick{color:#60a5fa;font-size:20px;font-weight:700;letter-spacing:.08em}
h1{font-size:58px;font-weight:800;line-height:1.15;margin-top:18px;color:#f8fafc}
h2{font-size:34px;font-weight:700;color:#f8fafc}
.sub{font-size:24px;color:#94a3b8;margin-top:18px}
.chips{display:flex;gap:12px;flex-wrap:wrap;margin-top:auto}
.chip{border:1px solid #334155;background:#111a2e;border-radius:999px;padding:9px 18px;font-size:19px;color:#cbd5e1}
.flow{display:flex;align-items:center;gap:10px;margin-top:40px;font-size:21px;color:#cbd5e1}
.flow b{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:10px 14px;color:#f1f5f9;font-weight:700}
.flow i{color:#475569;font-style:normal}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-top:28px}
.kpi{background:#111a2e;border:1px solid #1f2a44;border-radius:16px;padding:20px 22px}
.kpi .v{font-size:44px;font-weight:800;color:#f8fafc;line-height:1}
.kpi .l{font-size:18px;color:#94a3b8;margin-top:10px}
.kpi.ok .v{color:#34d399}
.issues{margin-top:26px;display:grid;grid-template-columns:1fr 1fr;gap:12px}
.iss{border-left:4px solid #f59e0b;background:#1a1a14;padding:12px 16px;border-radius:6px;font-size:19px;color:#e5e7eb}
.iss small{display:block;color:#a8a29e;font-size:15px;margin-top:4px}
</style>"""

def title():
    return BASE + """<div class="wrap">
<div class="kick">CELLECT · 2A 디지털 트윈</div>
<h1>배터리 셀 검사 · 등급 분류 ·<br>포장 라인 시연</h1>
<div class="sub">가상 라인 운전부터 PLC 제어, DB 기록, 관제 화면까지 한 흐름으로</div>
<div class="flow"><b>투입</b><i>→</i><b>OCV·IR 검사 ×4</b><i>→</i><b>ID 판독</b><i>→</i><b>A/B/C 분류</b><i>→</i><b>4셀 팔레트 포장</b><i>→</i><b>출고</b></div>
<div class="sub" style="margin-top:34px;font-size:20px;color:#64748b">시연 영상 · 2026-12-07 run 16 (89분 연속 운전) · 공용 PostgreSQL 기록</div>
<div class="chips"><span class="chip">Factory I/O</span><span class="chip">GX Works2 · Q03UDE 단일 CPU</span>
<span class="chip">Python 브리지</span><span class="chip">PostgreSQL</span><span class="chip">Grafana</span><span class="chip">GP-Pro EX HMI</span></div>
</div>"""

def hmi():
    p = lambda n: (HMI / f"{n}.png").as_uri()
    return BASE + f"""<div class="wrap" style="padding:56px 72px">
<div class="kick">⑧ HMI</div><h2 style="margin-top:10px">GP-Pro EX 운전 화면 · 8화면 작화</h2>
<div style="display:flex;gap:22px;margin-top:26px;align-items:flex-start">
<img src="{p('B100')}" style="width:720px;border-radius:10px;border:1px solid #334155">
<div style="display:flex;flex-direction:column;gap:16px">
<img src="{p('B200')}" style="width:330px;border-radius:8px;border:1px solid #334155">
<img src="{p('B400')}" style="width:330px;border-radius:8px;border:1px solid #334155"></div></div>
<div class="sub" style="margin-top:20px;font-size:21px">메인 운전 · 설비 · 검사·분류 · 포장·인계 · 알람 &nbsp;|&nbsp; <span style="color:#fbbf24">WinGP 실연결 미검증</span></div>
</div>"""

def results(r):
    row = lambda c, goal, v, ok, why: (f'<tr><td class="c">{c}</td><td class="g">{goal}</td>'
        f'<td class="v {"ok" if ok else "ng"}">{v}</td><td class="w">{why}</td></tr>')
    return BASE + f"""<style>
table{{width:100%;border-collapse:collapse;margin-top:22px;font-size:19px}}
td{{padding:11px 12px;border-bottom:1px solid #1f2a44;vertical-align:middle}}
.c{{color:#f1f5f9;font-weight:700;width:210px}} .g{{color:#94a3b8;width:120px}}
.v{{font-weight:800;width:230px}} .ok{{color:#34d399}} .ng{{color:#f87171}} .w{{color:#cbd5e1;font-size:16px}}
.hero{{display:flex;gap:16px;margin-top:22px}} .hero .kpi{{flex:1;padding:16px 20px}} .hero .v{{font-size:38px}}
</style><div class="wrap" style="padding:48px 72px">
<div class="kick">결과 · run {r['run']} · {r['minutes']}분 연속 운전 · 공용 DB 기준</div>
<h2 style="margin-top:10px">89분 무정지 운전, 모든 셀 추적 · 검증 기준은 5개 중 1개 달성</h2>
<div class="hero">
<div class="kpi"><div class="v">{r['tested']} → {r['pallets']}</div><div class="l">검사 셀 → 출고 팔레트</div></div>
<div class="kpi ok"><div class="v">{r['traced']}</div><div class="l">팔레트 셀 ID ↔ 측정 기록</div></div>
<div class="kpi ok"><div class="v">{r['events']} · 0</div><div class="l">DB 이벤트 · 유실</div></div>
</div>
<table>
{row('셀 ID 추적', '100%', r['traced'], True, '측정 → 판정 → 분류 → 적재까지 같은 셀 ID')}
{row('세트 전압 편차 감소', '50% 이상', r['spread'] + '%', False, 'B 레인 정체로 혼합 팔레트 6개 · 등급 폭 재검토 필요')}
{row('분류 오류', '0건', f"{r['wrong']}건 / {r['sorted']}셀", False, '재검 합격 셀이 NG 레인으로 감 (원인 추적 중)')}
{row('NG·재검 셀 유출', '0건', r['leak'], False, '원인 미확인')}
{row('비정상 8건', '8건 일치', '1건 시험', False, '통신 끊김만 시험 · PLC 알람 워드 미구현')}
</table></div>"""

def end():
    return BASE + """<div class="wrap" style="justify-content:center;align-items:center;text-align:center">
<div class="kick">CELLECT · 2A</div><h1 style="font-size:52px">감사합니다</h1>
<div class="sub">Digital Twin 2A · 2026-12-08 최종 발표</div></div>"""

def render(name, html):
    f = HERE / f"{name}.html"; f.write_text(html, encoding="utf-8")
    out = HERE / f"{name}.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--window-size=1280,720", f"--screenshot={out}", f.as_uri()], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(out)

if __name__ == "__main__":
    import json
    r = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")) if len(sys.argv) > 1 else None
    render("title", title()); render("hmi", hmi())
    if r: render("results", results(r))
