# 2A 통합 라인 실행

검수 브랜치는 팀 `main`의 `9460ecd`를 기반으로 한다. 팀은 이후 `b3ba696`에서 2층 씬을 `line_2a_packout4_2ff.factoryio`로 갱신했고 `5d0ccb8`과 `eeed643`에서 PACKOUT과 디바이스 코멘트를 갱신했다. 12/7 저녁 병합에서 `Team_2A.gxw`는 이 브랜치의 호환 GX 파일(`dd7c220`)을 유지했다. 팀 `eeed643` 파일은 설치된 GX Works2보다 새 버전으로 저장됐고 `5d0ccb8` 정리 이전 파일 기준이다. 그래서 지금 GXW에는 다음이 빠져 있다: `5d0ccb8`의 PACKOUT 정리(미사용 `OUT M2851`·`RST M2835` 삭제, `PACKOUT.csv`로 가져오기), `eeed643`의 MAIN 디바이스 코멘트 6개(X1030, Y1030, M2480, M2481, T281, D2102, CSV 없음: GX Works2에서 직접 입력), `5d0ccb8`이 GXW에만 저장한 PACKOUT 코멘트 수정. 모두 래더 동작은 바꾸지 않는다. 다음 통합 때 해당 PACKOUT을 호환 GX에서 다시 컴파일하고, 새 2층 씬의 포장 비전·스토퍼·벨트 매핑을 대조한 뒤 새 조합을 시운전한다. 아래 실행 절차와 run 15는 `packout3` 기준이다.

## 기본 실행 · 팀 최종 단일 CPU (12/7)

1. Windows에 GX Works2, GX Simulator2, MX Component, Factory I/O, Python 3.11 이상이 필요하다. 기존 브리지가 실행 중이면 해당 시연을 정상 종료한 뒤 전환한다. DB 기록 중이면 STOP 후 outbox 대기 0을 확인하고 기존 브리지를 종료해 회차를 닫는다.
2. [공통 브리지](../../공통%20브리지.pyw)의 **GX 프로젝트 열기**로 [Team_2A.gxw](../../plc/team_single_cpu/Team_2A.gxw)를 연다. Debug → Start/Stop Simulation에서 **Simulator A 한 대**를 RUN으로 올린다. MAIN·SORTER·PACKOUT을 이 프로젝트가 함께 실행한다.
3. **ON → 통합 씬 열기**로 [팀 씬](../../factoryio/scenes/line_2a_packout3.factoryio)을 연다. F4에서 Modbus TCP/IP Client, 127.0.0.1:502, Slave ID 1, Scale 100을 확인한다. Connect → Play → 초록 Start 순서로 시작한다.
4. 공통 브리지 창에서 GX와 Factory I/O 연결, 세 로봇의 READY를 확인한다. 상태와 추적 카운터는 [로컬 상태 화면](http://127.0.0.1:8765/health)에서 볼 수 있다. CLI 실행은 `START_TEAM_FINAL.cmd`, 파일·포트 점검은 `START_TEAM_FINAL.cmd --check`, 기존 3 CPU 구성은 `START_TEAM_FINAL.cmd --split`을 사용한다. 팀 DB 기록은 CLI의 `--db`를 명시할 때 켜진다. **기록·촬영 run은 `START_TEAM_FINAL.cmd --bridge-only --fresh --db`로 시작한다.** `--fresh`는 GX Simulator2를 STOP→RUN 해 래더 첫 스캔 초기화(포장 로봇 단계·팔레트 카운터)를 다시 실행하고 이전 재측정 추적 상태를 지운다. 이 옵션 없이 이전 상태를 복원하면 측정 기록에 셀 ID가 빠진다(run 13). 이어서 Factory I/O 씬을 다시 연다.

GXW를 더블클릭할 때 GX Works2가 종료되면 이미 열린 GX Works2에서 Project → Open으로 통합 프로젝트를 연다. `.factoryio` 파일 연결이 없는 PC에서는 View → Open Console에서 `scene.load_from_path(r"D:\se4nchoi\cellect-commissioning\factoryio\scenes\line_2a_packout3.factoryio")`를 실행한다. F4 → Configuration에서 디지털 출력 **132**, Coils **69**, 숫자 입력 **19**를 확인한다. [Factory I/O 콘솔 문서](https://docs.factoryio.com/manual/console/)

▶(Play)가 눌리지 않거나 원격 조작 중이면 같은 콘솔에서 `scene.start_in_run_mode = True`를 입력한 뒤 `scene.load_from_path(...)`로 씬을 다시 열면 바로 실행 모드로 열린다. 콘솔 입력은 한 줄씩 Enter로 실행한다.

| 항목 | 통합본에서 쓰는 설정 |
|---|---|
| 포장 레인 A/B/C | pil2ya의 L1/L2/L3. 공통 브리지가 레인별 XYZ 피드백, READY/ARM, Grab 응답 후 50 ms 대기를 처리한다. 포장 단독 GUI는 별도 시연에 사용한다. |
| 컨베이어 | Factory I/O 출력 117~130은 M2000을 따르고, 출력 131은 재검 복귀 스토퍼 Y1030이다. STOP 시 해당 벨트 14개가 멈춰야 한다. |
| 셀 ID | 숫자 입력 19개 중 16~18이 레인별 픽업 비전이다. D2603~D2605에서 실물을 읽고 M2828/M3036/M3056의 상승 시 적재를 기록한다. |
| 속도 | 포장 레인 속도 동작은 해당 PACKOUT 래더와 씬 조합에서 확인한다. 후보 GXW는 팀 MAIN, `5d0ccb8` 정리 전 PACKOUT, MC5 측정을 추가한 SORTER를 실행한다. |

이번 후보의 바탕은 재검 복귀 스토퍼와 신규 셀 등급 비율 변경을 반영한 팀 `e579a25`다. 이 위에 SORTER 328스텝과 브리지의 포장 레인 불일치 추적을 적용했다. 포장 비전으로 나중에 식별된 셀은 이전 `lost` 판정을 정정하고, 다른 레인에서 포장된 경우 이벤트에 `expected_lane`을 남긴다.

첨부된 `Cellect_2A_Team_Final_20261207.zip`의 GXW는 `1a29fb4`의 파일과 일치한다. 첨부 씬에는 `Roller Stop 12`가 없고, 검수에 사용한 원격 `packout3` 씬에는 해당 스토퍼와 X1030/Y1030 매핑이 있다.

팀 `2177efb`의 PACKOUT에서 테스트 셀 에미터 3개를 제거했다. 팀 원격 GXW가 설치된 GX Works2보다 새 버전으로 저장되어, 동일한 팀 PACKOUT CSV를 열 수 있는 통합 GXW에 가져와 다시 컴파일했다. Simulator B에서 MAIN·PACKOUT·SORTER 다운로드 및 실행을 확인했다. M2801을 켜도 M2850·M3002·M3016은 모두 0이었고, MC5 입력 1건에서 D2588이 0에서 1로 증가했다. 아래 run 15는 이 세 명령을 제거하기 전 같은 씬에서 수행했다. 세 테스트 에미터 출력은 해당 씬에 연결되어 있지 않았다.

팀 2층 씬 `line_2a_packout4_2f.factoryio` (`7f18a19`)에는 c16 배치 수정이 들어갔다. 이 씬은 출력 117개·Coils 68개·숫자 입력 16개다. 포장 비전 3개와 재검 복귀 스토퍼·센서, 벨트 출력 14개를 반영한 뒤에 동일 실행 프로필로 별도 검수한다.

### 12/7 수정본 실연동 검수 · DB run 15

Factory I/O 최신 `packout3` 씬, GX Simulator2 B, 독립 Modbus 브리지로 운전했다. T3에서 재검 대상 한 건을 의도적으로 만들었다. 로컬에서 검사 이벤트 60건, 분류 53건, 포장 49건을 수집했다. 포장 49건의 ID는 모두 픽업 비전에서 읽었다. 별개로 픽업에 도달하지 않은 요청 1건이 `lost`로 남았다.

검수 도중 캡처한 검사 52건·분류 44건·포장 40건을 팀 DB의 `commissioning` 회차로 전송했다. 136건 모두 INSERT됐으며 회차를 종료했다. 아래 두 셀의 1차와 2차 행을 팀 DB에서 다시 읽었다.

| 원래 셀 ID | 검사 이력 | 재검 후 결과 |
|---|---|---|
| `R0015-002272` | T3 재검 요청 → 2A-RT 3730 mV, 37 mΩ, B | 새 물리 ID 2307, B 레인 포장 |
| `R0015-002276` | T2 재검 요청 → 2A-RT 3710 mV, 51 mΩ, C | 새 물리 ID 2314, MC5 출구 이후 분류 비전에서 관측되지 않음 |

후속 재현 때 `/health`의 `remeasure.return_pending`과 `oldest_returns`에서 MC5 출구(D2032)까지 읽혔지만 분류 비전(D2030)에 도달하지 않은 셀을 추적할 수 있다. 해당 구간에서 재검 셀의 복귀가 재현되어야 통합 운전을 통과로 판정한다.

복귀 경로는 MC5 출구 → c23 → 스토퍼(X1030/Y1030) → c26 → 검사기 출구 합류 → c6 → c16(D2030)이다. 빈 본선에서 재검 셀 한 개를 보내고, 열리기 전 X1030 감지와 Y1030 해제, D2030의 동일 물리 ID를 차례로 확인한다. 이어서 검사기 4 배출(M2433)과 겹치는 조건에서 스토퍼가 잡았다가 단독으로 통과시키는지 확인한다. 한 개도 실패하면 그 지점의 벨트·롤러·센서 위치부터 점검하고, 겹치는 조건에서만 실패하면 배출 인터록과 이송 간격을 점검한다.

run 15 이후 브리지에서 픽업 비전이 건너뛴 셀의 원래 ID와 예정 레인을 `cell.pick_missed` 이벤트로 남긴다. 같은 ID가 나중에 포장되면 `cell.packed`에 `recovered_pick_miss`를 기록한다. 해당 신호는 픽업 미검출을 의미한다. 물리 낙하 여부를 판단하려면 씬을 함께 확인한다.

### SCADA와 HMI 검수

Grafana의 `battery-db` 연결로 run 15 검사 52건을 조회했다. 2A-RT 항목에는 두 셀의 2차 검사가 각각 표시됐다. HMI는 게이트웨이 응답까지 확인했다. 팀 GP-Pro EX 프로젝트는 4.09.600에서 저장되어 현재 PC의 4.08에서 열기에 실패했다. 원격 `codex/scada-hmi-ui`의 `d72dc5a`에는 갱신된 대시보드와 Python HMI 프로토타입이 있다. 최종 화면과 조작은 해당 버전의 장비에서 다시 검수해야 한다.

### 12/7 단일 CPU 실제 시운전

12:57에 DB를 끄고 새 씬에서 START했다. GX Simulator2 A에 MAIN·SORTER·PACKOUT을 쓰고 PLC 및 Factory I/O ONLINE, 포장 로봇 3대 READY를 확인했다. 13:03 기준 A/B/C에 각각 2셀을 적재했고 6건 전부 픽업 비전으로 ID를 확인했다. B/C 벨트 속도는 대기 수가 2에 이르자 0.60 V로 내려갔다. MC5 복귀 2건은 D2588 순번이 0인 상태에서 재측정값 없이 들어왔다.

13:03:38에도 적재는 2/2/2였고 분류 대기열은 3/4/5였다. 약 27초간 읽은 스냅샷에서 A/B 픽업 센서는 0과 1이 모두 관측됐지만 세 레인의 클램프 입력은 계속 1이었다. 공용 배출 After 센서 M3075/M3076에서는 통과를 확인하지 못했다. 감속 동작과 별개로 세 번째 픽업에서 클램프 해제와 로봇 단계 비트를 GX에서 추적해야 한다.

**원인과 조치 (13:17).** 픽업 비전을 x 259(로봇 x 260, 갠트리 안)에 두어 적재가 2셀 뒤에 멈췄다. 비전이 없던 run 11은 13/11/16셀까지 적재했다. 비전을 갠트리 밖 레인 벨트 위 x 249로 옮긴 뒤 C 레인이 4셀 팔레트를 배출하고 8셀, 10셀까지 적재했다. 적재 19건 중 18건을 픽업 비전으로 식별했다. 1건은 C 레인 입구에서 떨어져 `lost`로 처리됐고, 다음 셀 ID는 밀리지 않았다.

### DB 기록 시운전 · run 14

12/7 13:44:34 START, 13:59:45 STOP 완료, 14:00 DB 회차 종료(KST). `--fresh` 적용 후 측정 80셀의 ID가 모두 저장됐다. 직전 run 13은 측정 72건 전부에서 ID가 빠졌다. A/B/C는 각각 17/15/21셀을 적재했고, 53건을 모두 비전으로 식별했다. 브리지가 전송한 197건과 DB 저장 건수가 일치했고, 미전송·실패·중복은 0건이었다. [최종 검수 SQL 출력](run-14.txt)

| 항목 | 결과 |
|---|---|
| 전압 편차 | 4셀 적재를 기록한 12팔레트에서 평균 편차 202.5 → 193.3 mV, 4.5% 감소. 목표 50% 미달 |
| 분류 요청 | 62셀 모두 검사 판정과 일치. 목표 표본 100셀에는 미달 |
| 요청과 적재 대조 | NG 셀 `R0014-000438`은 NG 요청 후 C-2의 1번 슬롯에, 재측정 대상 `R0014-000497`은 분류 요청 기록 없이 C-3의 4번 슬롯에 기록됨 |
| 적재 추적 | 측정 기록과 연결 53/53, 중복 0건, 등급 혼합 2팔레트, 회차 종료 시 미완성 3팔레트 |
| 재측정 | MC5 복귀 19건, 측정값 수신 0건. 비정상 8건 시험은 별도 수행 필요 |

NG와 재측정 셀이 C 레인 적재에 기록된 원인을 확인하려면 같은 셀 ID의 D2030·D2561·M2544, C 분기 센서 X1102와 피벗 Y1102, 픽업 비전 D2605를 한 시계열로 잡는다. 이전 셀이 피벗을 떠나기 전에 다음 셀의 분기 명령이 들어오는지와 픽업 비전이 그 셀을 계속 잡는지 확인한다.

### PLC 팀에 확인할 항목

- **측정기 출구 합류와 U자 코너**. 본선의 앞 셀이 합류점을 지날 때 측정기 출구에서 새 셀을 내보내면 두 셀이 겹칠 수 있다. 통합 씬은 출구 센서 X1041~X1071을 연결하지만 본선 점유 확인용 X1044/X1054/X1064는 연결하지 않는다. 역할①의 원안대로 본선 센서를 추가하고, 해당 합류점이 비었을 때만 MAIN에서 배출을 허가한다. 빈 씬에서 단일 셀도 코너에 떨어지면 `c6` → `Curved Belt Conveyor 1 CW` 이음과 가이드를 별도로 점검한다. [역할① I/O 표](../role1/역할1_IO표.txt)
- **레인 입구 셀 유실**. 같은 레인에 셀이 7초 간격으로 들어오는데 로봇은 한 셀에 10초 이상 걸린다. 0.60 V 감속 중 앞 셀이 입구에 남아 있으면 피벗 암이 다음 셀을 밀어 넣으며 앞 셀을 떨어뜨린다. 단순히 3.70 V로 고정하면 셀이 붙어 픽업 센서 상승 엣지(`LDP M2710/M2730/M2790`)가 생기지 않아 로봇이 멈춘다. 근본 수정은 픽업 시작을 레벨 조건으로 바꾸고 사이클 중 재진입을 막는 것이다: L1 `LD M2710 · AND M2501 · ANI M2523 → SET M2522`, L2 `… ANI M2831 → SET M2830`, L3 `… ANI M2851 → SET M2850`. 이 변경 후에는 3.70 V 고정을 함께 시험한다. 그전까지 떨어진 셀은 브리지가 `lost`로 처리해 기록 ID를 지킨다.
- **재측정**. 통합 GX의 SORTER에 D2588 순번과 D2590~D2592 측정값을 추가했다. 로컬 시험 입력 33건에서 A/B/C/NG와 원래 셀 ID를 대조했다. [PLC 재측정 계약](../role2/remeasure-contract.md)

### 생산·재검 시간 분리안

- 생산 중 재검 대상을 R1 앞에 버퍼링한다. NG는 독립된 R2로 보낸다.
- 재검 대기 구간이 차기 전에 신규 투입을 막고, 이미 투입된 셀은 분류기까지 보낸다. M2000은 유지한다.
- 본선이 비고 검사기 배출이 끝나면 R1 → E1 → MC5를 한 셀씩 통과시킨다. D2588 게시와 복귀 경로 이탈을 확인한 뒤 다음 셀을 보낸다. 재검 대기와 복귀 경로가 비면 생산을 재개한다.

전환 조건에는 구간별 진입·이탈 수와 점유 센서가 필요하다. 검사기 출구끼리의 동시 합류는 본선 점유 확인용 센서와 배출 인터록으로 막는다. 빈 씬에서 단일 셀도 떨어지면 c6과 곡선 벨트 사이의 물리 이송을 따로 확인한다.

`packout3`는 검사기 출구 감지 X1041·X1051·X1061·X1071을 연결한다. 본선 점유 확인용 X1044·X1054·X1064를 추가한다면 해당 지점이 비었을 때만 MAIN에서 새 셀 배출을 허가한다. 생산·재검을 전환할 때는 M2000을 유지해 이송 중인 셀과 ID 큐를 이어간다.

### 낙하 추적

같은 레인의 다음 셀이 비전에 잡히면 먼저 요청됐던 셀은 `lost` 후보로 집계한다. 다른 레인이나 늦은 픽업에서 그 ID가 다시 잡히면 최근 후보 집계를 정정한다. 비전 사이에서 바닥으로 떨어지면 정확한 위치와 시각은 현재 I/O로 확인할 수 없다. 다음 비전까지 읽히지 않은 셀은 물리 낙하 확정이나 DB 폐기로 기록하지 않는다.

### 생산·재검 시간 분리안

- **생산**. 역할①이 신규 셀을 투입한다. 재검 대상은 R1 앞 전용 대기 구간에 받는다. 현재 SORTER의 X1104 하강 → E1 발사 경로에는 재검 허가 조건이 필요하다. NG는 별도 출구 R2에서 배출한다. NG 처리도 늦춰야 한다면 NG 출구에 독립 대기 구간을 둔다.
- **비우기**. 대기 구간이 차기 전에 신규 투입을 막고, 이미 측정 중이거나 본선에 있는 셀은 분류기까지 보낸다. 용량을 정할 때 정지 시점에 이미 투입된 셀 몫도 남긴다. M2000은 유지하고 신규 투입과 역할① 배출 허가를 분리한다. 운전 중 물리 셀과 ID 큐는 유지한다.
- **재검**. 역할① 배출 완료와 공유 경로의 재공 0을 확인한 뒤 역할① 신규 배출을 막고, R1 → E1 → MC5를 한 셀씩 통과시킨다. 다음 셀은 앞 셀의 측정 결과 게시(D2588)와 복귀 경로 이탈을 확인한 뒤 보낸다. 재검 대기와 복귀 경로가 모두 비면 생산을 재개한다.

전환은 센서가 잠깐 꺼지는 순간보다 구간별 진입·이탈 건수와 점유 센서를 함께 써서 판정한다. 이 방식은 재검 복귀와 정상 배출의 동시 합류를 줄인다. 정상 생산 중 검사기끼리의 합류에는 본선 점유 인터록도 필요하다.

## 기존 분리형 시운전 (12/6 기록)

pil2ya 3라인 포장(`1db4ba6`)을 팀 라인에 붙인 판. 브랜치 `feat/packout-3line`.

| 파일 | 내용 |
|---|---|
| `factoryio/scenes/line_2a_packout3.factoryio` | `line_2a_fixed_candidate` 씬에서 1라인 포장만 3라인으로 교체. ①·② 배치·포트 그대로 |
| `bridge/config/line_2a_packout3.toml` | 위 씬 전용 브리지 설정 (`fixed_candidate` + `fix/cell-pack-id` 수집 규칙 기준) |
| `factoryio/tools/swap_packout_3line.py` | 씬·`[fio]` 목록 생성기. pil2ya 씬이 바뀌면 다시 실행 |

## 실행

1. **GX Works2 3개를 하나씩, 이 순서로.** 프로젝트 열기 → Debug › Start/Stop Simulation → GX Simulator2에서 그 칸 RUN 켜질 때까지 기다린 뒤 다음 것.
   시뮬레이터 번호는 시작 순서로 매겨지고 브리지는 A=1, B=2, C=3으로 읽는다.
   1. A: `plc/role1/pivot_arm_sorter.gxw`
   2. B: `plc/role2/zone2_sorter.gxw`
   3. C: `plc/pil2ya_packout_3line/packout_3line_q03ude.gxw` (MAIN.csv를 Q03UDE로 읽어 둔 것, 1036스텝. `plc/pil2ya_packout.gxw`는 옛 1라인이라 아님)
   - 저장하지 않는다. "Too many windows being monitored (ES:02000003)"는 화면 모니터만 멈추는 것, OK.
   - GX Simulator2 창(왼쪽 위)은 닫지 말 것 (시뮬레이터 3대가 다 꺼짐). 최소화는 됨.
2. pil2ya 단독 브리지(`packout_ladder_analog_bridge.py`)는 **끈다.** 포트 502는 팀 브리지 하나만.
3. 브리지. DB에 안 쓸 때:
   ```powershell
   py -3 -m bridge --config bridge/config/line_2a_packout3.toml
   ```
   DB에 쓸 때 (공용 battery DB에 `purpose=demo` run이 생김. 저장소 설정은 `enabled = false` 그대로 두고 사본으로):
   ```powershell
   py -3 -c "import re,sys,pathlib as p; s=p.Path('bridge/config/line_2a_packout3.toml').read_text('utf-8'); p.Path(sys.argv[1]).write_text(re.sub(r'(?m)^enabled = false(\s+# Integration)', r'enabled = true\1', s), 'utf-8')" $env:TEMP\packout3-db.toml
   py -3 -m bridge --config $env:TEMP\packout3-db.toml
   ```
   키는 사용자 환경 변수 `BATTERY_API_URL`·`BATTERY_API_KEY` (write:2a). 시작 로그에 `DB run N started (demo)`가 떠야 함.
4. Factory I/O에서 `line_2a_packout3` 열기 → ▶ → F4 → Connect (Modbus TCP Client 127.0.0.1:502, 씬에 저장돼 있음). Esc로 화면 복귀.
5. `http://127.0.0.1:8765/health`: `plc.link` ONLINE/GOOD, `fio.link` ONLINE, `fio.motion` 3개 `ready: true`.
   `links`의 rework가 `blocked: RESTART_RECONCILIATION_REQUIRED`면 (이전 실행 상태를 읽은 것) STOP → RESET → START 한 번.
6. 라인 시작: 씬 Start 버튼 또는 `POST /commands {"action":"START"}`.
7. 끝낼 때: STOP → `/health`의 `collector.outbox.pending` 0 → 브리지 Ctrl+C (run 종료가 DB에 기록됨).

### 기록·촬영 run 전에 깨끗하게 리셋 (12/7)

라인을 중간에 건드렸거나(셀·팔레트를 옮김) 브리지를 재시작했으면 기록 run 전에 전부 초기화한다.

1. STOP → `outbox.pending` 0 → 브리지 Ctrl+C (탭을 ✕로 닫지 말 것: run 종료가 안 남는다).
2. PLC 3대: GX Works2 창마다 Online › Remote Operation → STOP 실행 → RESET 실행 (A, B, C 순서). RESET 후 자동으로 RUN으로 돌아온다.
   - Debug › Start/Stop Simulation으로 껐다 켜면 시뮬레이터가 안 꺼지고 "working simulator에 연결" 질문만 나온다. 그때는 예(Y)로 연결한 뒤 Remote Operation을 쓴다.
   - 시뮬레이터 프로세스를 강제로 끄면 GX가 "System start-up failed"를 띄운다. `ECMonitoringLogger`도 끈 뒤 GX를 다시 열면 된다.
3. Factory I/O: 씬 리셋(⟲). 셀·팔레트가 처음 위치로 돌아온다.
4. 브리지 다시 시작 (새 DB run). `bridge/logs/`의 rework 상태 파일은 지워도 된다.
5. `/health` 확인 후 START.

GX Simulator2 창(왼쪽 위)이 Factory I/O의 FILE 메뉴를 가린다. Factory I/O에서는 Ctrl+O로 씬을 연다.

## 주소 (팀 ↔ 래더)

래더는 고치지 않았다. 브리지가 주소를 옮긴다.

| 팀 주소 | 래더(Simulator C) | 내용 |
|---|---|---|
| M2800~M2899 | M2500~M2599 | 운전·일시정지·리셋(M2801~M2803), L1 스텝 |
| M2700~M2799 | 같음 | L1 출력·센서, L2·L3 센서 일부 |
| **M3000~M3099** | **M2800~M2899** | L2·L3 출력·센서·스텝 (팀 M2800대는 이미 사용 중) |
| D2060~D2080, D2600~D2602 | 같음 | 로봇 XYZ, 벨트 속도, 미픽업 수 |

예: L2 로봇 READY = 래더 M2843 = 팀 M3043. L3 Grab = 래더 M2823 = 팀 M3023.
1라인 때 있던 `D2067 ← D2030` 비전 미러는 뺐다 (3라인에서 D2067은 L2 로봇 X).

## 확인한 것 / 안 한 것

확인 (Factory I/O·GX 없이, 메모리 PLC로):
- ①·② 포트 137개는 교체 전후 장치 주소 동일. ② ID 비전(Vision Sensor 11) 유지
- 센서·로봇 위치가 래더 원래 주소로 들어감, 로봇 3대 READY, L2만 ARM일 때 L2만 목표로 이동하고 L1·L3는 제자리
- 브리지 시험 81개 통과 (실패 2개는 이 작업 전부터: 1라인 매핑 시험, 타이밍 불안정한 HMI 시험)

12/6 GX Simulator2 3대 + Factory I/O로 실제 실행:
- [x] 3라인 MAIN.csv → Q03UDE 새 프로젝트 Read from CSV: 1036스텝, 오류 없음, Simulator C에 쓰기 됨
- [x] ②가 등급별로 미는 셀이 L1·L2·L3로 들어가고 세 로봇 모두 픽업·적재 동작 (4분간 ② 라우팅 13건)
- ② ID 비전 밑 벨트 c16과 재작업 벨트 c18·c23·c26이 `line_2a_fixed_candidate` 씬에서 포트가 빠져 있었다
  (af2b542부터, 설정에는 Y1136·Y1121·Y1126·Y1129가 있음). 셀이 ② 비전까지 못 가서 포장도 멈췄음.
  생성기가 `line_2a_packout_candidate`의 같은 포트로 채운다. `line_2a_fixed_candidate` 자체는 아직 그대로.
  **재작업 루프 벨트 c2·c4·c12·c13·c24는 아직 없다.** `line_2a_fixed_candidate` 씬에 벨트 객체 자체가 없어서 생성기가 채울 수 없음.
  설정의 Y1111·Y1113·Y111B·Y1127·Y1133은 `line_2a_packout3`에서 아무것도 안 돌린다 (의도적으로 뺀 것인지 모름).
- GX Simulator2 창(왼쪽 위)을 닫으면 시뮬레이터 3대가 모두 꺼진다. 최소화만.

12/6 밤 DB까지 (집 PC, DB run 7 `demo`, 13:14~13:29 UTC, 약 10분):
- [x] DB 입력: 브리지가 보낸 61건 = DB `event_log` 61건 (중복·outbox 대기·dead 0). `cell.test_end` 56건 → `cell` 50개
  (A 13, B 7, C 14, 재측정 15, NG 1), `cell_inspection` 50건 (T1~T4 모두). 셀 ID 없는 측정 4건은 아래. run 종료도 기록됨.
- [x] ② ID 라우팅: 등록 46, 등급대로 라우팅 42. 확인한 셀은 DB 등급과 같음 (예: ID 868 → 등급 1, DB `R0007-100868` A).
- [x] 라인 시작 직후 rework가 `RESTART_RECONCILIATION_REQUIRED`로 막혀 있었음 (이전 실행의 `bridge/logs/rework-state.json`). 막힌 동안의 측정은 셀 ID 없이 들어감. STOP → RESET → START로 풀림.

**12/6 밤에 찾은 문제 (다음에 볼 것):**
- [ ] **재측정 셀이 측정기를 다시 안 거침.** 재측정(5) 16건, rework 들어감 11·나옴 5 (22:28 기준), 그런데 `attempt = 2` 측정이 하나도 없음.
  rework에서 나온 셀은 새 ID로 ②에 도착 (856←833, 870←838, 904←864, 914←869), 브리지가 원래 ID로 되돌리지만 새 등급이 없어 ②가 NG(9)로 보냄.
  씬에서 rework 벨트가 측정기 입구로 돌아가는지, 아니면 ②로 바로 가는지부터. 위의 빠진 재작업 루프 벨트 5개가 후보 (확인 안 함).
- [ ] **T1 출구 ID 놓침.** 운전 중 T1 배출에서 `id=0`이 2번 (22:21:13 등급 5, 22:23:54 등급 2). 그 셀은 DB에 셀로 안 남고 ②에서 NG로. T2~T4는 없음.
- [ ] 재측정 비율이 높음 (56건 중 16건), 재측정 셀은 모두 IR 0. 씬 측정값 설정인지 측정 타이밍인지 모름.
- [ ] 포장 컨베이어 하나가 멈춤 (사용자 확인, 어느 것인지 미확인). 끝날 때 레인 벨트 속도 D2066/D2073/D2080 = 370, 미픽업 D2600~2602 = 0, 로봇 3대 ready.
  팔레트가 레인에 쌓인 채였음. 아래 첫 항목(팔레트 배출·합류)일 가능성.

**안 함 (라인 PC에서 확인):**
- [ ] 레인마다 4셀 적재 → 팔레트 배출 → 공용 컨베이어 합류 (두 레인 동시 배출 포함)
- [ ] 레인 벨트는 ② 것을 쓴다 (pil2ya 씬의 같은 자리 벨트는 중복이라 뺌). 아날로그 감속(미픽업 2 이상 → 0.6 V)이 걸리는 벨트가 실제로 셀을 싣는 벨트인지

## PLC 담당이 12/6 안에 봐 줄 것

- 위 첫 항목 (CSV 변환)과 한 번 통째로 돌려 보기
- `cell.packed` 규칙용 주소: 레인별 "셀 놓음" 비트. 래더 M2528/M2836/M2856(적재 Z 도착 흡착 해제)이 후보 → 팀 주소 M2828/M3036/M3056. 팔레트 슬롯 수는 C400~C402 (팀으로 안 넘어옴, 필요하면 래더에서 D로 복사)

## 12/7 브리지 추가: 재측정 등급, 레인·적재 이벤트

PLC 담당이 확인할 것 3가지:

1. **② 재측정:** [docs/role2/remeasure-contract.md](../role2/remeasure-contract.md)대로 ② 래더에 MC5 재측정 값(D2590~D2592, 순번 D2588)을 추가한다. 추가하기 전에는 복귀 셀이 지금처럼 NG다.
2. **등급과 레인의 대응:** 등급 1/2/3 → L1/L2/L3로 가정했다(`[lanes]` 설정). 다르면 설정의 `grade`만 바꾼다.
3. **셀 놓음 비트:** 래더의 M2528/M2836/M2856("적재 Z 도착 흡착 해제", 셀마다 한 번 ↑)을 팀 주소 M2828/M3036/M3056으로 읽는다.

브리지가 하는 일 (`bridge/lanes.py`):

- ②에 등급을 넘길 때(D2030) `cell.sorted`를 보낸다. A/B/C는 `2A-LA/LB/LC`, 등급을 알던 NG는 `2A-RJ2`다. 이때 셀 ID를 그 레인의 대기 줄에 넣는다.
- 놓음 비트가 ↑이면 픽업 비전이 본 셀로 `cell.packed`(`2A-BOX`)를 보낸다. 팔레트 번호는 `A-1`, `A-2`처럼 레인별로 매기고, 슬롯은 1~4다.
- 비전이 읽은 ID 앞에서 누락된 셀은 `lost`로 센다. 비전 판독이 없으면 분류 대기 순서를 따르고, 양쪽에 ID가 없으면 `missing`으로 센다.
- 확인은 `/health`의 `links`에서 한다. `lanes`의 `sorted`·`packed`·`missing`·`queued`, `grade_id.remeasure`의 `paired`·`missing`을 본다.
