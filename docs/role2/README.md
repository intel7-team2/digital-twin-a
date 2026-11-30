# 역할② 합류 · 분류 · 재측정 (김동혁)

`2026/11/30` 기준 단독 시운전 완주본입니다.
**GX Works2 + GX Simulator2 + Zone2BridgeV2 (`Modbus TCP 127.0.0.1:502` ↔ `MX Component`) + Factory I/O (`Modbus TCP/IP Client`)** 구성으로 동작합니다.

## 파일 목록

<table>
  <thead>
    <tr>
      <th>경로</th>
      <th>내용</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>plc/role2/zone2_sorter.gxw</code></td>
      <td>②번 구역 래더 (<code>Q03UDE</code>, GX Works2 Simple Project, 10렁)</td>
    </tr>
    <tr>
      <td><code>plc/role2/zone2_v2_comments.csv</code></td>
      <td>GX Works2 디바이스 코멘트 (최신 벨트 확장 <code>Y1130~Y1136</code> 및 ID 추적 <code>D2579~D2587</code> 반영, UTF8 BOM)</td>
    </tr>
    <tr>
      <td><code>plc/role2/Zone2BridgeV2.cs</code></td>
      <td>②번 단독 시운전 무설치 브리지 (<code>127.0.0.1:502</code> ↔ MX Component 국번 1, 등급 주입 · 전 공정 ID 및 MC5 재측정 FIFO 승계 · CSV 기록)</td>
    </tr>
    <tr>
      <td><code>plc/role2/run_zone2_v2.bat</code></td>
      <td><code>csc.exe (x86)</code> 자동 컴파일 및 브리지 실행 배치 파일 (외부 패키지 설치 불필요)</td>
    </tr>
    <tr>
      <td><code>factoryio/scenes/role2_sorter.factoryio</code></td>
      <td>Factory I/O 씬 (Pivot Arm Sorter 4대 · MC5 재측정 루프 · 비전 3대 전부 <code>All ID</code>)</td>
    </tr>
    <tr>
      <td><code>docs/role2/역할2_IO표.html</code></td>
      <td>②번 구역 I/O 할당표 · 디바이스 코멘트 검색 · 10렁 래더 정리 (브라우저로 열기)</td>
    </tr>
    <tr>
      <td><code>docs/role2/README.md</code></td>
      <td>②번 구역 실행 안내 및 입출력 매핑 문서 (현재 문서)</td>
    </tr>
  </tbody>
</table>

## 단독 시운전 실행 순서

1. **GX Works2**: `plc/role2/zone2_sorter.gxw` 열기 → `Debug` → `Start/Stop Simulation` (`RUN` 초록불 확인, Communication Settings Utility 국번 `1`).
2. **브리지 실행**: `plc/role2/run_zone2_v2.bat` 더블클릭 → `[PLC 연결 성공]` 및 `127.0.0.1:502` 대기 확인.
3. **Factory I/O**: `factoryio/scenes/role2_sorter.factoryio` 열기 → `Drivers (F4)` → `Modbus TCP/IP Client` (`127.0.0.1:502`, Slave ID `1`) → `CONNECT` 초록 체크 확인 → `Play (▶)`.
4. **시운전 조작 (브리지 콘솔 키)**:
   * `1` : `M2699` (② 단독 운전) ON / OFF 토글
   * `2` : `M2508` (분기 억제 스위치, A/B/C 미작동 순환 점검용) ON / OFF 토글
   * `3` : `M2510` (`Y110A`, MC5 Lid / Base 모드 전환)
   * `4` : `M2507` (초기 빈 컨베이어 `E1` 수동 1발 발사)
   * `5` : 상단 비전 자동 등급 주입 모드 전환 (`자동:공식분포` → `자동:순환12359` → `수동모드`)
   * `6` : 수동 1건 즉시 등급 주입 (`D2561` + `M2544` 펄스)
   * `7` : `M2509` (카운터 `C300 ~ C302` 리셋)
   * `Q` : 안전 종료 (`M2699 = OFF` 후 연결 해제)
5. **권장 확인 절차**: `1`(운전 ON) → `4`(초기 1발 발사) → `5`(순환 `1/2/3/5/9` 선택) → `A / B / C / 재측정(MC5 루프) / NG` 5종 분기 및 ID 승계 로그 확인.

## 구현 및 검증 완료 내역

* **컨베이어 및 Pivot 벨트 일괄 제어 (`Belt = 48/48`)**: `Rung 02` 에서 `K4Y1110`, `K4Y1120`, `K4Y1130` 3그룹 일괄 ON/OFF (`Input 16 ~ 54` 실연결 30개 벨트 정상 가동 확인).
* **A / B / C / NG 4대 Pivot Arm Sorter 분기 (`1.7초`, `K17`)**:
  * 상단 `Vision Sensor 11 (ID)` 통과 시 등급 코드 수신(`D2561`, `M2544`) → `Zone A (D2500)` → `Zone B (D2520)` → `Zone C (D2540)` → 하단 Sorter (`D2560`) 릴레이 FIFO 동작.
  * 배터리 셀 등급 판정 공식 (팀 확정 규격 반영):
    1. `R = 0` → `5` (재측정, 하단 직진 → `MC5` 재측정 루프)
    2. `V < 350` 또는 `V > 380` 또는 `R > 60` → `9` (NG, 하단 Pivot 0 분기 → `R2` 최종 폐기)
    3. `V × R < 11000` → `1` (A), `11000 <= V × R < 16500` → `2` (B), `16500 <= V × R` → `3` (C)
* **전 공정 단일 ID 추적 및 MC5 재측정 원래 ID 승계**:
  * 상단 진입 · 재측정 입구(`R1` 앞) · `MC5` 출구 비전 3대 모두 `All ID` 모드로 구성.
  * 재측정 구간에서 기존 셀이 `R1` 으로 제거되고 `E1` 으로 재생성될 때, 입구(`D2031`) → 출구(`D2032`) FIFO 매핑으로 새 물리 ID 에 **원래 셀 ID 를 자동 승계** (`4연속 45초` 1:1 매칭 및 `2회차` 다중 재측정 원래 ID 복원 실측 검증 완료).
  * A / B / C / NG 출구 통과 시 각 출구별 원래 셀 ID 를 PLC (`D2584 ~ D2587`) 와 콘솔에 기록하며, 운전 정지(`M2501 = 0`) 시 추적 큐와 레지스터 자동 초기화.
  * 실행 시 로컬에 `zone2_v2_db_log.csv` 및 `zone2_v2_rework_id_log.csv` (UTF8 BOM) 자동 기록 (실행 산출물이므로 Git 제외).

## Factory I/O Modbus TCP ↔ PLC I/O 매핑

실제 `factoryio/scenes/role2_sorter.factoryio` 배선 기준입니다.

### 1. 디지털 입력 (Factory I/O Coil → PLC `X`)

<table>
  <thead>
    <tr>
      <th>Modbus 핀</th>
      <th>PLC 주소</th>
      <th>Factory I/O 태그</th>
      <th>역할</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>Coil 0</code></td><td><code>X1100</code></td><td><code>DS_A</code></td><td>A 분기 앞 Diffuse 센서</td></tr>
    <tr><td><code>Coil 1</code></td><td><code>X1101</code></td><td><code>DS_B</code></td><td>B 분기 앞 Diffuse 센서</td></tr>
    <tr><td><code>Coil 2</code></td><td><code>X1102</code></td><td><code>DS_C</code></td><td>C 분기 앞 Diffuse 센서</td></tr>
    <tr><td><code>Coil 3</code></td><td><code>X1103</code></td><td><code>DS_1</code></td><td>하단 NG Pivot 앞 Diffuse 센서</td></tr>
    <tr><td><code>Coil 4</code></td><td><code>X1104</code></td><td><code>DS_2</code></td><td>재측정 입구 R1 앞 Diffuse 센서 (하강 엣지 <code>E1</code> 발사)</td></tr>
  </tbody>
</table>

### 2. 수치 입력 (Factory I/O Holding Register → PLC `D`)

<table>
  <thead>
    <tr>
      <th>Modbus 핀</th>
      <th>PLC 주소</th>
      <th>Factory I/O 태그 (모드)</th>
      <th>역할</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>Holding Reg 0</code></td><td><code>D2030</code></td><td><code>Vision Sensor 11 (ID)</code> (<code>All ID</code>)</td><td>상단 진입 셀 ID 판독 · 등급 주입 및 재합류 ID 복원 트리거</td></tr>
    <tr><td><code>Holding Reg 1</code></td><td><code>D2031</code></td><td>MC5 입구 비전 (<code>All ID</code>, <code>R1</code> 앞)</td><td>재측정 진입 셀 원래 ID FIFO 적재</td></tr>
    <tr><td><code>Holding Reg 2</code></td><td><code>D2032</code></td><td>MC5 출구 비전 (<code>All ID</code>, <code>MC5</code> 뒤)</td><td>재생성된 새 물리 ID 에 원래 ID 승계</td></tr>
  </tbody>
</table>

### 3. 디지털 출력 (PLC `Y` → Factory I/O Input)

<table>
  <thead>
    <tr>
      <th>Modbus 핀</th>
      <th>PLC 주소</th>
      <th>Factory I/O 태그</th>
      <th>역할</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>Input 0</code></td><td><code>Y1100</code></td><td><code>Pivot Arm Sorter 1 Turn</code></td><td>A 등급 분기 Turn (코드 1, <code>T300 K17</code> = 1.7초)</td></tr>
    <tr><td><code>Input 1</code></td><td><code>Y1101</code></td><td><code>Pivot Arm Sorter 2 Turn</code></td><td>B 등급 분기 Turn (코드 2, <code>T301 K17</code> = 1.7초)</td></tr>
    <tr><td><code>Input 2</code></td><td><code>Y1102</code></td><td><code>Pivot Arm Sorter 3 Turn</code></td><td>C 등급 분기 Turn (코드 3, <code>T302 K17</code> = 1.7초)</td></tr>
    <tr><td><code>Input 3</code></td><td><code>Y1103</code></td><td><code>Pivot Arm Sorter 0 Turn</code></td><td>하단 NG 분기 Turn (코드 9, <code>T303 K17</code> = 1.7초)</td></tr>
    <tr><td><code>Input 4</code></td><td><code>Y1104</code></td><td><code>Pivot Arm Sorter 0 Belt (+)</code></td><td>하단 NG Pivot 벨트 상시 구동</td></tr>
    <tr><td><code>Input 5</code></td><td><code>Y1105</code></td><td>(예비)</td><td>미연결 예비 출력</td></tr>
    <tr><td><code>Input 6</code></td><td><code>Y1106</code></td><td><code>E1</code></td><td>재측정용 Emitter (<code>T304 K5</code> = 0.5초 펄스)</td></tr>
    <tr><td><code>Input 7</code></td><td><code>Y1107</code></td><td><code>R1</code></td><td>재측정 입구 Remover 상시 ON</td></tr>
    <tr><td><code>Input 8</code></td><td><code>Y1108</code></td><td><code>R2</code></td><td>최종 NG 폐기 Remover 상시 ON</td></tr>
    <tr><td><code>Input 9</code></td><td><code>Y1109</code></td><td><code>Machining Center 5 (Start)</code></td><td>재측정 MC5 Start 상시 ON</td></tr>
    <tr><td><code>Input 10</code></td><td><code>Y110A</code></td><td><code>Machining Center 5 (Produce Lids)</code></td><td>MC5 Lid / Base 모드 (<code>M2510</code> 연동)</td></tr>
    <tr><td><code>Input 11</code></td><td><code>Y110B</code></td><td><code>Machining Center 5 (Reset)</code></td><td>운전 시작 시 초기 Reset 0.5초 (<code>T305 K5</code>)</td></tr>
    <tr><td><code>Input 16 ~ 27</code></td><td><code>Y1110 ~ Y111B</code></td><td><code>c1 ~ c12</code></td><td>컨베이어 1그룹 일괄 구동 (<code>K4Y1110</code>)</td></tr>
    <tr><td><code>Input 32 ~ 42</code></td><td><code>Y1120 ~ Y112A</code></td><td><code>c17 ~ c27</code></td><td>컨베이어 2그룹 일괄 구동 (<code>K4Y1120</code>)</td></tr>
    <tr><td><code>Input 48 ~ 50</code></td><td><code>Y1130 ~ Y1132</code></td><td><code>Pivot Arm Sorter 1 / 2 / 3 Belt (+)</code></td><td>A / B / C Pivot 벨트 3그룹 일괄 구동 (<code>K4Y1130</code>)</td></tr>
    <tr><td><code>Input 51 ~ 54</code></td><td><code>Y1133 ~ Y1136</code></td><td><code>c13 ~ c16</code></td><td>컨베이어 3그룹 일괄 구동 (<code>K4Y1130</code>)</td></tr>
  </tbody>
</table>

### 4. 브리지 자동 기록 ID 추적 레지스터 (`D2579 ~ D2587`)

<table>
  <thead>
    <tr>
      <th>PLC 주소</th>
      <th>기록 내용 (운전 정지 <code>M2501=0</code> 시 자동 0 초기화)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>D2579</code></td><td>재측정 입구 (<code>R1</code> 앞) 에서 읽은 원래 셀 ID</td></tr>
    <tr><td><code>D2580</code></td><td>MC5 출구에서 승계 부여된 원래 셀 ID</td></tr>
    <tr><td><code>D2581</code></td><td>MC5 출구에서 새로 생성된 물리 ID</td></tr>
    <tr><td><code>D2582</code></td><td>해당 셀의 재측정 누적 횟수</td></tr>
    <tr><td><code>D2583</code></td><td>현재 재측정 구간 대기 큐 개수 (<code>RWQ</code>)</td></tr>
    <tr><td><code>D2584</code></td><td>A 등급 분류 완료 셀 원래 ID</td></tr>
    <tr><td><code>D2585</code></td><td>B 등급 분류 완료 셀 원래 ID</td></tr>
    <tr><td><code>D2586</code></td><td>C 등급 분류 완료 셀 원래 ID</td></tr>
    <tr><td><code>D2587</code></td><td>NG 최종 분기 완료 셀 원래 ID</td></tr>
  </tbody>
</table>

## 추후 팀 통합 시 연결할 구역 경계 메모

* **①번 구역 → ②번 구역**:
  * `Rung 01` 의 단독 운전 접점 `M2699` 아래에 팀 공통 운전 `M2000` 을 `OR` 병렬 추가합니다.
  * `Rung 04` 의 등급 수신(`M2544`, `D2561`) 을 역할 ① 측정기 4대 출구 인계 신호(`M2900 ~ M2903`, `D2405 / D2415 / D2425 / D2435`) 와 연결합니다.
* **②번 구역 → ③번 구역 (포장)**:
  * A / B / C 각 Pivot 출구 컨베이어를 역할 ③ 인계 구간과 물리 연결하고, `D2584 ~ D2586` 으로 분류 완료 셀의 원래 ID 를 전달합니다.
* **디바이스 대역 및 팀 공통 브리지 통합**:
  * 최종 합본 시 팀 전체 디바이스 표 및 공통 브리지 설정으로 일괄 추합하여 반영합니다.
