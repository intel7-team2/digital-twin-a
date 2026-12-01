# 2A 중간점검 현황 (2026-12-01)

> 작성 se4nchoi (DB·API·브리지, SCADA/HMI 지원). 오늘 오전 실제로 돌려서 확인한 것만 "확인"으로 적었다.
> 자세한 설계: [브리지 설계](../bridge-plan.md) · [브리지 사용법](../../bridge/README.md) · [HMI 검토](../hmi/ux-review.md) · [SCADA 검토](../scada/ux-review.md) · [알람 계약](../hmi/alarm-contract.md)

## 1. 한눈에

| 영역 | 상태 | 오늘 확인한 것 |
|---|---|---|
| **전체 라인 씬** | ①②③ 씬을 하나로 병합 (`factoryio/scenes/line_2a_full.factoryio`) | Factory I/O에서 열리고 ①+② 래더로 운전됨 |
| **PLC** | ① 투입·측정, ② 합류·분류·재측정 래더가 GX Simulator2 A·B에서 동시 실행 | ③ 포장 래더는 Q03UDV라 이 PC GX Works2 1.77에서 열리지 않음 |
| **브리지 (PLC ↔ Factory I/O ↔ HMI ↔ DB)** | 하나의 프로그램이 두 PLC를 함께 봄, 스캔 약 110~190 ms | ①→② 셀 등급 넘김, STOP/RESET/START, 하트비트, 알람 |
| **DB·API (팀 공용)** | 운영 중, 이벤트 → 셀·검사·알람 테이블 자동 반영 | 실데이터 run 5 (셀 18, 합격률 94.4 %), run 6 (전체 라인 운전 중) |
| **SCADA (Grafana)** | 대시보드 데이터 소스 고정, DB 뷰 14개, 알림 규칙 4개 | §5 |
| **HMI (GP-Pro EX)** | 화면 8장 작화, 브리지 HMI 서버(MC 3E) 시험 완료 | 화면은 아직 태그 미연결 ("PLC 미연동"), WinGP 실접속 전 |

## 2. 전체 라인 (병합 씬)

![전체 라인](img/01_full_line.jpg)

오른쪽: ① 측정기(머시닝 센터) 4대 · 가운데: ① 합류 벨트 → ② 본선 · 왼쪽: ② A/B/C 분류 레인 → ③ Pick & Place·턴테이블 · 왼쪽 위: ② 재측정(MC5).

![②·③ 구역](img/04_role2_role3_area.jpg)

- 세 씬은 처음부터 같은 바닥 좌표로 그려져 있어 위치는 그대로 두고, **이웃 공정을 흉내 내던 대역만 뺐다**:
  ②의 입구 Emitter (① 셀 대신), ③의 Pusher 3개·셀 Emitter 3개 (② 출구 셀 대신), ③이 복사해 둔 ②의 레인 벨트·센서·ID 비전.
  ① 마지막 벨트는 ②의 c6 벨트 위에서 끝나게 2 m로 바꿨다. ②의 재측정 복귀 루프(c26 → c2 → c6)는 그대로.
- 병합 도구: `python factoryio/tools/merge_line.py` (원본 씬 3개는 그대로, 누가 씬을 고치면 다시 실행).
- 병합하며 찾은 문제: 씬마다 I/O 번호가 0부터라 44개가 겹쳐 **③ 센서가 ① Start 버튼으로 읽힘** → 종류별로 다시 번호.
- Modbus 드라이버 하나 (비트 입력 36, 비트 출력 87, 아날로그 입력 6, 출력 4). 점마다 원래 역할·PLC 디바이스: `line_2a_full.io.csv`.

## 3. 브리지

![GX Simulator2 A·B](img/03_gx_simulator2_ab.jpg)

```text
 Factory I/O (병합 씬) ──Modbus :502──▶ 2A 브리지 ──MX Component──▶ GX Simulator2 A (① 래더)
                                          │                    └──▶ GX Simulator2 B (② 래더)
   GP-Pro EX / WinGP ──MC 3E :5010──────▶ │
   라이브 API :8765 (/health /snapshot /alarms /commands)
                                          └──HTTPS POST /events──▶ 공용 API ──▶ DB (battery) ──▶ Grafana
```

| 기능 | 오늘 결과 |
|---|---|
| 두 PLC를 한 프로그램에서 (디바이스 범위로 나눔) | ① X1000~/Y1000~/M2000~2499, ② X1100~/Y1100~/M2500~2699, 하트비트·운전 비트는 둘 다 |
| ①→② 넘김 (②의 C# 브리지가 하던 등급 주입) | ① 측정기 1 배출(M2403 ↑) → ② D2561 등급 + M2544. 운전 중 등급 C·C·A·B 전달, ② ID 비전(D2030)이 셀을 읽고 대기열 D2500 → D2520 → D2540 이동 |
| 스캔 속도 | MX 호출을 PLC마다 한 번(ReadDeviceRandom/WriteDeviceRandom)으로 묶어 530 ms → 110~190 ms |
| 안전 | STOP 최우선, PLC 끊김 시 Factory I/O 출력 OFF, Factory I/O 끊김 시 운전 해제, 하트비트 |
| 시험 | 자동 시험 36개 통과 |

`/health` 스냅숏 (운전 중): [img/bridge-health.json](img/bridge-health.json) — PLC ONLINE, 스캔 약 156 ms, 오류 0.

## 4. DB · API (팀 공용)

```text
브리지 이벤트 (cell.test_end, alarm.*, hmi.command)
  → POST /events (API 키, 재전송해도 한 번만)
  → event_log → 트리거(08) → cell · cell_inspection · alarm
  → SCADA 뷰(07) → Grafana
```

| run | 내용 | 셀 | 합격 | NG | 합격률 |
|---|---|---|---|---|---|
| 4 | 가짜 데이터 (화면 개발용) | 100 | 84 | 9 | 90.3 % |
| 5 | **실데이터** ① 단독 운전 (09:36~09:40) | 18 | 17 | 1 | 94.4 % |
| 6 | **실데이터** 전체 라인 ①+② 운전 (10:12~, 10:37 기준) | 114 | 100 | 7 (+대기 7) | 93.5 % |

- 수집기 상태(`v_collector_status`), 누락 순번(`v_event_gaps`), 데이터 신선도(`v_feed_freshness`)가 DB에서 보인다.
  run 6 기준: 수집기 이벤트 117건, 대기 0, 끊김 아님. 데이터 신선도 OK (마지막 수신 16 s 전, 5분간 28건).
- 측정기별 (run 6, `v_tester_summary`): T1 30건 NG 3.3 % · T2 28건 3.6 % · T3 29건 10.3 % · T4 27건 7.4 %, 평균 OCV 3638~3662 mV, 평균 IR 37~39 mΩ (편향 ±14 mV 이내).
- 역할① 래더 수정(11/30) 반영 확인: T2 등급이 V×R 규칙대로, T4 저항 정상.

## 5. SCADA (Grafana)

12/1 10:45, 이 PC에서 팀 provisioning 그대로 Grafana 13.3.1을 띄워 확인 (`docs/scada/Start-Grafana.ps1`, DB는 SSH 터널).

| 확인 항목 | 결과 |
|---|---|
| 데이터 소스 `battery-db` (고정 UID, 11/30 통일) | **Database Connection OK** — 다른 PC에서도 대시보드가 열림 |
| 대시보드 | 10개 로드 (01 메인 ~ 05 추적, 관제·발표용, Production DB, 모의·라이브) |
| 알림 규칙 (`provisioning/alerting/battery-db-rules.yaml`) | 4개 로드, 모두 정상(health ok): 2A 수신 끊김 · 상·비상 알람 열림 · LOT 보류 · 인계 수신 확인 지연 → 지금은 조건 없음(inactive) |

**관제·발표용 화면 — 전체 라인 run 6 실데이터** (셀 182, 최종 PASS 164 · NG 9 · 재검 대기 9, 수신 상태 "최근 수신 있음"):

![SCADA 관제·발표용](img/10_scada_presentation.jpg)

**04 품질·설비 분석** (최종 전기 NG율 5.1 %, 측정기별 건수·NG율, OCV·IR 추이):

![SCADA 품질·설비](img/12_scada_quality_equipment.jpg)

| 01 메인 · 회차 총괄 | 02 공정 관제 |
|---|---|
| ![01](img/11_scada_main.jpg) | ![02](img/13_scada_process.jpg) |

- 아직 "미수집"인 칸: 외관 검사(VIS2), Kit·박스·인계, 설비 상태·장애 시간 — 래더가 해당 이벤트(외관 결과, 박스 적재, 설비 상태)를 아직 내지 않음. 브리지 규칙만 추가하면 들어갈 수 있게 DB·뷰는 준비됨.
- 남은 것(SCADA 담당): 화면을 `07_scada_views.sql` 뷰 기반으로 정리 (S1~S4, 패널 SQL 몇 줄), 알람 배너·신선도 배너.

## 6. HMI (GP-Pro EX)

| B100 메인 운전 | B210 검사기 상세 |
|---|---|
| ![B100](../hmi/gp-pro-ex/B100.png) | ![B210](../hmi/gp-pro-ex/B210.png) |
| **B500 알람** | **B300 검사·분류** |
| ![B500](../hmi/gp-pro-ex/B500.png) | ![B300](../hmi/gp-pro-ex/B300.png) |

- 화면 8장(B100~B510) 작화 완료 (11/30 chsw5179). 아직 **값·버튼이 태그에 연결되지 않음** (화면에 "PLC 미연동"/"미수집" 표시).
- 브리지 쪽 HMI 서버는 준비됨: WinGP가 브리지를 Q PLC로 보고 접속 (`127.0.0.1:5010`, MC 3E 바이너리).
  START/STOP/RESET/알람 확인/부저 정지 버튼 처리, 판정 기준 변경 권한·범위 검사, 허용 목록 밖 쓰기 거절, PLC 끊김 시 통신 오류 표시 — 자동 시험으로 확인.
- 알람·탑 라이트: 알람 22건 정의(`docs/hmi/alarms.csv`), PLC 팀용 계약(D2910~ 알람 워드, M2204 점멸, M2210~ 램프).
- 남은 것: WinGP가 있는 PC에서 브리지 접속, 화면 부품에 태그 연결 (`io-map.csv`).

## 7. 오늘 운전에서 막히는 곳 (원인 확인됨)

| 위치 | 증상 | 원인 | 담당 |
|---|---|---|---|
| ① 측정기 2~4 출구 | 셀이 출구 벨트 끝에 쌓임 | 합류 내보내기 래더가 측정기 1에만 있음 (M2413/M2423/M2433 없음) | ① |
| ② A/B/C 레인 끝 | 셀이 레인 끝에서 멈춤 | ③ 포장 래더가 이 PC에서 안 돌아 Pick & Place가 안 가져감 | ③ |
| ② 재측정(MC5) | 셀이 엉킴 | 재측정 셀 순서(FIFO)를 C# 브리지가 관리하던 부분이 래더에 없음 | ② |

브리지·PLC·DB는 정상 (①→② 넘김 10건 이상, PLC 오류 0, DB 누락 0). 시연은 ① 단독 → DB → SCADA를 주로, 전체 라인은 "①→② 연결까지 확인"으로 보여 준다.

## 8. 남은 일 (12/5~6 통합 시험, 12/8 발표)

| 할 일 | 담당 |
|---|---|
| ① 측정기 2~4의 합류 내보내기 (지금은 측정기 1만 ②로 보냄) | PLC ① huks13 |
| ② 셀 ID 추적(D2584~)을 C# 브리지에서 래더로 | PLC ② kdh00-dot |
| ③ 포장 래더: pil2ya PC에서 실행 또는 Q03UDE 변환 → 공통 브리지에 연결 | PLC ③ pil2ya |
| 알람 워드·점멸·탑 라이트, HMI 명령 비트(M2260~), 측정완료 비트(M24n2) | PLC 팀 |
| HMI 화면 태그 연결, WinGP 실접속 | HMI 담당 |
| Grafana 대시보드를 뷰 기반으로 정리 (S1~S4) | SCADA 담당 |
| ③ 아날로그 출력(로봇 XYZ) 실제 운전 확인, 셀 ID 연계 | 브리지·DB (se4nchoi) |
