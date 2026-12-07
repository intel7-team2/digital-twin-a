# Cellect 2A GP-Pro EX 가져오기용 화면

[작화 설계](../gp-pro-ex-screen-plan.md)의 Base Screen 8개를 **임시 800×480 PNG**로 그렸다. 각 PNG는 GP-Pro EX에 가져오기 위한 배경 원본이다. PNG에는 칸·라벨·단위만 있고 값 자리는 비어 있다. 값·상태·`미수집` 같은 표시는 그 자리에 GP-Pro EX 표시기를 올려 보여 준다 (배경 글자와 겹치지 않게). 버튼 동작과 표시기 데이터는 프로젝트 안에서 연결한다. 사진 속 글자가 프로젝트에서 편집 가능한 문자 객체로 변환되지는 않는다.

색은 고성능 HMI 방식: 바탕·칸은 회색, 색은 알람·이상에만 쓴다 (STOP 테두리만 빨강). 기준은 [HMI UI 검토](../ux-review.md) §4.

| 화면 | PNG | PC/AT Base 번호 |
| --- | --- | --- |
| 메인 운전 | [B100.png](B100.png) | 1 |
| 설비 관제 | [B200.png](B200.png) | 3 |
| 검사기 상세 | [B210.png](B210.png) | 2 |
| 보조 설비 상세 | [B220.png](B220.png) | 4 |
| 검사·분류 | [B300.png](B300.png) | 5 |
| 포장·인계 | [B400.png](B400.png) | 6 |
| 알람 | [B500.png](B500.png) | 7 |
| 판정 기준 조회 | [B510.png](B510.png) | 8 |

| 창 (Window Screen) | PNG | 크기 · 위치 | 열리는 때 |
| --- | --- | --- | --- |
| W900 비상정지 | [W900.png](W900.png) | 800×480 · (0, 0) | `estop_observed` = 1이면 어느 화면이든. 닫기 버튼 없음, 비상정지 해제 + RESET 성공 시 닫힘 |
| W910 확인 | [W910.png](W910.png) | 480×300 · (160, 90) | START · RESET 누를 때. 조건 5줄 ✓/✗, 모두 ✓일 때만 확인 활성 |

## 작화에 가져오기

1. GP-Pro EX에서 대상 표시기 모델과 해상도를 확인한다. Base Screen 번호는 위 표에 맞춰 만든다.
2. 화면 목록에서 대상 Base Screen의 **Change Attributes → Background Image → Browse**로 PNG를 지정한다. [Pro-face 화면 속성 안내](https://www.proface.com/data/manual/gpproex/v4_0/refer/mergedProjects/draw/starttoquit_pr_screenproperties.htm)
3. 부품은 [`layout.csv`](layout.csv)의 좌표(800×480 기준)에 놓는다. 렌더 스크립트가 PNG와 함께 만든다.
   - `value` → Numeric/Text Display. `font_px` 글자 크기, 값은 왼쪽 정렬, 단위가 그려진 오른쪽 끝은 비워 둔다.
   - `lamp` → 상태 램프(칸 전체를 상태색으로). 정상은 회색, 이상만 우선순위색 + 모양.
   - `switch` → 화면 전환·명령 스위치. `note`에 이동할 화면(`→ B210`)이나 동작이 있다.
   - `alarm_banner`(모든 화면) · `alarm_list`(B500) → GP-Pro EX 알람 배너 · 알람 표시기.
   - `symbol`은 [io-map.csv](io-map.csv) 이름. 비어 있으면 아직 할당표에 없는 값이다.
4. 공통 틀 (모든 화면 같은 자리): 상태 줄 0–36 · 알람 배너 36–80 (부저 정지 · 알람 확인) · 본문 88–396 · 메뉴 5개(108×60) · RESET · STOP 404–476. 상세 화면(B210 · B220 · B510)은 본문 왼쪽 위 `←` 버튼으로 돌아가고, 하단 메뉴는 부모 탭(설비 · 알람)을 강조한다. START·STOP·RESET은 이번 오프라인 작화에서 작동을 배정하지 않는다.

**12/1 배치 변경:** 위 공통 틀로 칸 위치가 바뀌어, `Cellect-2A-PCAT.prxe`에 이미 놓인 Footer 1 메뉴 스위치, 메인 T1–T4 카드 스위치, 검사기 상세 `← 메인 운전` 스위치, 메인 숫자 표시기 4개(`DD_0000`~`DD_0003`)는 `layout.csv` 좌표로 다시 놓아야 한다.
5. 화면 전환과 터치 위치는 GP-Pro EX 자체 시뮬레이션에서 확인한다.

## 크기 변경

Windows PowerShell 7에서 아래 명령으로 PNG를 다시 생성한다. 원본의 화면 비율을 유지하며 남는 공간에는 같은 배경색을 채운다. 실제 장치가 800×480과 다른 비율이라면 출력과 터치 영역을 검수한다.

```powershell
pwsh -NoProfile -File .\docs\hmi\gp-pro-ex\Render-BaseScreens.ps1 -Width 800 -Height 480
```

## 실물 HMI 없이 PC에서 검수하기

[`Cellect-2A-PCAT.prxe`](Cellect-2A-PCAT.prxe)는 GP-Pro EX 4.09.600에서 저장한 800×480 PC/AT 프로젝트다. Base 1~8은 공통 Footer 1을 사용한다. 하단 메뉴에는 GP-Pro EX의 **Change Screen Switch**가 배치되어 있다. **Simulation**(`F12`)에서 하단 메뉴를 직접 눌러 **메인(1) → 설비(3) → 검사·분류(5) → 포장·인계(6) → 알람(7) → 메인(1)** 순으로 이동되는 것을 확인했다. 메인의 **T1–T4** 카드와 검사기 상세의 **← 메인 운전**도 기존 전환 스위치를 사용한다. 개별 검사기 선택과 START·STOP·RESET은 연결 전이다. 운전 명령과 LOT 보류는 [오프라인 시제품](../prototype/README.md)에서 연습할 수 있다.

### 메인 숫자 표시기

네 지표는 GP-Pro EX의 읽기 전용 **Numeric Display**다. 현재 `[#INTERNAL]`의 부호 없는 16비트 값을 표시하며, 아래 주소는 PC 시뮬레이션용이다.

| 지표 | 부품 ID | 내부 워드 |
| --- | --- | --- |
| 투입 셀 | `DD_0000` | `USR00111` |
| 재검 대기 | `DD_0001` | `USR00112` |
| 완료 Kit | `DD_0003` | `USR00123` |
| 열린 알람 | `DD_0002` | `USR00124` |

**F12 → Address View → Current Screen**에서 해당 워드의 **State**를 바꾸고 공통 유효 비트 `[#INTERNAL]USR0001100`을 켠다. Address View를 접으면 화면에 지표가 표시된다. 네 값 `25 / 2 / 1 / 6`과 투입 셀 `24 → 25` 자동 갱신을 확인했다. 유효 비트를 끄면 네 지표 모두 `미수집`으로 돌아간다.

실제 연동에서는 승인된 브리지 주소로 네 **Monitor Word Address**와 공통 **Visibility Animation-Bit**을 바꾼다. 누계의 범위에 맞춰 워드 폭과 표시 자릿수를 확인한다. 네 값의 갱신이 완료되고 데이터가 유효할 때만 유효 비트를 켜는 방식과 통신 단절 시 오래된 표시를 숨기는 방식을 브리지 담당자와 합의한다. 상세 화면의 OCV·IR과 Cell/Kit ID는 표시 부품 및 실제 주소 연결이 남아 있다.

GP-Pro EX 4.09.600 Limited Edition에서 `IPC Series (PC/AT)` → `PC/AT` → `800×480 (WVGA)`를 선택하면 이 폴더의 PNG를 원본 해상도로 쓸 수 있다. PLC 주소는 실제 연결이 승인되기 전까지 연결하지 않고, 화면 배치와 터치 전환은 편집기 상단의 **Simulation**에서 검수한다. [GP-Pro EX 시뮬레이션 설정](https://www.proface.com/data/manual/gpproex/v4_0/refer/mergedProjects/simulation/simulation_sg_simulation.htm)

WinGP는 별도 Windows 런타임으로, 4.09.600 **Disc 2**에서 설치한다. 설치 후 매뉴얼에 따라 PC를 재시작한다. 이 PC에서 WinGP 실행과 Trial 시작 화면의 **3시간 제한**을 확인했다. 상시 구동에는 PC/AT용 WinGP 라이선스가 필요하다. 같은 PC에서 배포를 검증할 경우 Transfer Tool에서 대상 주소 `127.0.0.1`을 직접 지정하고, 편집기의 에디션에서 WinGP로 전송할 수 있는지 확인한다. [WinGP 설치](https://www.proface.com/data/manual/gpproex/v4_0/refer/mergedProjects/wingp/wingp_pr_install.htm) · [동일 PC 전송](https://www.proface.com/data/manual/gpproex/v4_0/refer/mergedProjects/wingp/wingp_mm_pcssame.htm)

## I/O 할당표 인수

[io-map.csv](io-map.csv)의 `symbol`은 화면에서 사용할 이름이다. 새 화면 부품을 만들 때 이 이름을 기준으로 연결한다. `screen`은 작화 설계 ID이며 실제 Base 번호는 위 표를 따른다. 주소가 확인되기 전에는 `pending`으로 유지한다. 기능 사용 여부는 실제 관측 값과 품질을 확인한 뒤 판단한다. [표시 데이터 및 명령 계약](../interfaces.md) · [PoC와 v2 주소 대응](../plc-tag-map.md)

| 항목 | I/O 할당표를 받은 뒤 적용할 내용 |
| --- | --- |
| `bit`, `word` | 브리지가 HMI에 게시하는 읽기 전용 포인트. 확인한 `device`, 해당 GP 드라이버가 받는 `gp_address`, 조원과 확인한 I/O 표 버전을 `reference`에 기록하고 `approved`로 바꾼다. 워드는 단일 워드다. |
| `bridge` | Cell/Kit ID, 측정 묶음, 시각, 여러 슬롯처럼 데이터 폭·유효 조건·갱신 순서가 필요한 항목. 브리지 계약 참조를 기록한다. 화면용 주소를 게시할 수 있는지 확인한 후 표현을 정한다. |
| START·STOP·RESET | 화면은 브리지 요청을 보낸다. `command_id`로 접수와 결과를 묶고, 실제 운전 상태는 관측 포인트로 표시한다. 명령 경로의 승인 및 응답 검증 전에는 실제 동작을 연결하지 않는다. PLC 쓰기는 브리지가 담당한다. |

저장소 루트에서 실행하면 주소표 형식과 승인 상태를 확인할 수 있다.

```powershell
python -B .\docs\hmi\gp-pro-ex\prepare_io.py
```

승인된 비트·단일 워드가 생기면 저장한 I/O 할당표 사본에서 대상 디바이스의 가져오기 파일을 생성한다. `device`에는 GP-Pro EX에 구성한 브리지 디바이스 이름을 동일하게 입력한다.

```powershell
python -B .\docs\hmi\gp-pro-ex\prepare_io.py --map .\docs\hmi\gp-pro-ex\io-map.csv --device '<브리지 디바이스 이름>' --output .\gp-read-symbols.csv
```

GP-Pro EX에서 **Common Settings → Symbol Variable → Utility → Import → Other Formats**를 사용한다. 대상 디바이스를 확인하고 데이터 시작 행 `2`, 열 `Name / Type / Address`, 비트 `BIT`, 워드 `WORD`를 선택한다. 이름이 같은 심볼은 가져오기 시 덮어쓰므로 기존 정의와 대조한 후 프로젝트 사본에서 먼저 검수한다. [Pro-face 심볼 가져오기 안내](https://www.proface.com/data/manual/gpproex/v4_0/refer/mergedProjects/draw/draw_sg_symbolother.htm)

주소표 검사기는 통신을 열지 않는다. 실제 주소의 드라이버 문법과 비트/워드 범위는 승인된 할당표와 GP-Pro EX 가져오기 결과로 검증한다.

## 알람 램프

8개 PNG 공통 헤더에 위험·주의·운전 램프 위치를 추가했다. 배경은 회색과 `미수집`을 표시한다. 점등·소등과 연결 품질은 [오프라인 시제품](../prototype/README.md)에서 검수할 수 있다.

PC/AT 프로젝트의 Base 1 메인 운전 화면에는 적색 Lamp 부품 `SL_0001`을 적용했다. GP-Pro EX에서 **Simulation (F12) → Address View → Current Screen**을 열고 `SL_0001`의 State를 누르면 HMI 내부 주소 `[#INTERNAL]USR0011000`이 바뀐다. 0 → 1 → 0에서 적색 소등 → 점등 → 소등을 확인했다. 이 주소는 로컬 검수용이다. 황색·녹색 Lamp와 실제 브리지 주소 연결은 후속 작업이다.

GP-Pro EX에서 화면 좌표 기준 원 지름 11 px, 왼쪽 위 좌표 (324, 41), (401, 41), (478, 41)에 각각 `alarm_lamp_red`, `alarm_lamp_amber`, `alarm_lamp_green`을 사용하는 Lamp 부품을 배치한다. 점등·소등 표시는 `alarm_lamps_valid`와 `bridge_link`가 유효할 때만 사용하고, 나머지 경우는 회색 및 관측 상태 문구를 표시한다. 실제 점멸이 필요하면 PLC가 발행하는 관측을 사용한다. I/O 할당표의 램프 주소는 협의 전까지 `pending`으로 유지한다.
