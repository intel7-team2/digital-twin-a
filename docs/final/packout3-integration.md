# 3라인 포장 통합 실행 (12/6)

pil2ya 3라인 포장(`1db4ba6`)을 팀 라인에 붙인 판. 브랜치 `feat/packout-3line`.

| 파일 | 내용 |
|---|---|
| `factoryio/scenes/line_2a_packout3.factoryio` | `line_2a_fixed_candidate` 씬에서 1라인 포장만 3라인으로 교체. ①·② 배치·포트 그대로 |
| `bridge/config/line_2a_packout3.toml` | 위 씬 전용 브리지 설정 (`fixed_candidate` + `fix/cell-pack-id` 수집 규칙 기준) |
| `factoryio/tools/swap_packout_3line.py` | 씬·`[fio]` 목록 생성기. pil2ya 씬이 바뀌면 다시 실행 |

## 실행

1. **GX Simulator2 C**: `plc/pil2ya_packout_3line/MAIN.csv`(+ `comments.csv`)를 **Q03UDE 새 프로젝트**에 Read from CSV → F4 변환 → Simulator C 시작 → Online Write to PLC. (원본 Q03UDV는 GX Works2 1.77에서 안 열림. 1라인 때와 같은 방법)
2. A(①), B(②)는 지금처럼.
3. pil2ya 단독 브리지(`packout_ladder_analog_bridge.py`)는 **끈다.** 포트 502는 팀 브리지 하나만.
4. ```powershell
   python -m bridge --config bridge/config/line_2a_packout3.toml
   ```
5. Factory I/O에서 `line_2a_packout3` 열기 → ▶. 연결 설정은 씬에 저장돼 있음 (Modbus TCP Client 127.0.0.1:502, Scale 100).
6. 상태: `http://127.0.0.1:8765/snapshot`의 `fio.motion`에 로봇 3개가 모두 `ready: true`인지.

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
- GX Simulator2 창(왼쪽 위)을 닫으면 시뮬레이터 3대가 모두 꺼진다. 최소화만.

**안 함 (라인 PC에서 확인):**
- [ ] 레인마다 4셀 적재 → 팔레트 배출 → 공용 컨베이어 합류 (두 레인 동시 배출 포함)
- [ ] 레인 벨트는 ② 것을 쓴다 (pil2ya 씬의 같은 자리 벨트는 중복이라 뺌). 아날로그 감속(미픽업 2 이상 → 0.6 V)이 걸리는 벨트가 실제로 셀을 싣는 벨트인지

## PLC 담당이 12/6 안에 봐 줄 것

- 위 첫 항목 (CSV 변환)과 한 번 통째로 돌려 보기
- `cell.packed` 규칙용 주소: 레인별 "셀 놓음" 비트. 래더 M2528/M2836/M2856(적재 Z 도착 흡착 해제)이 후보 → 팀 주소 M2828/M3036/M3056. 팔레트 슬롯 수는 C400~C402 (팀으로 안 넘어옴, 필요하면 래더에서 D로 복사)
