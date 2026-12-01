# 측정기 1~4 합류 패치 사본 (2026-12-01)

담당자 huks13 검토용. 상위 `plc/role1/pivot_arm_sorter.gxw` 원본은 바꾸지 않았다.
사용자의 원격 업데이트 요청으로 게시하는 검토용 사본이며, 담당자 원본을 대체하지 않는다.

## 변경

- 측정기 2~4에도 배출 중 비트 M2413/M2423/M2433과 T221/T231/T241을 적용.
- Y101A~Y101C를 측정기 1의 Y1019와 같이 `운전 AND (끝 센서 OFF OR 배출 중)`으로 구동.
- M2450으로 T250 K30을 구동하여 측정기 1에 셀이 없어도 공용 간격을 해제.
- T250 완료 시 M2450뿐 아니라 T250 자체도 RST. 같은 스캔에서 다음 배출이
  M2450을 다시 SET하면 완료된 타이머가 유지되어 간격이 무너지는 문제를 방지.
- 배출 비트는 최소 0.7초 유지하고 출구 센서가 OFF가 된 뒤 해제한다. 센서가
  계속 ON이면 같은 셀을 3초마다 다시 인계하지 않는다. 네 배출 비트 모두를
  확인하여 느린 셀의 배출이 끝나기 전에 다른 측정기가 합류하지 못하게 한다.
- CSV 스텝 크기 표에 END=1, RST T=4를 명시. RST T는 기존 QCPU CSV
  `plc/pil2ya_packout.csv`의 T7 RST(328→332)와 같은 크기.

최종 출력은 UTF-16 탭 구분, 385개 명령, END 위치 602, 총 603스텝이다.

## 파일과 재현

- `pivot_arm_sorter.merge.gxw`: 최종 보완본 프로젝트 사본.
- `role1_main_merge.csv`: GX Works2 Edit → Read from CSV File 입력.
- `patch_role1_merge.py`: 패치 전 GX CSV를 입력받는 스크립트. 이미 패치한 CSV에는 적용하지 않는다.
- `verify_merge_gap.py`: 생성된 CSV의 합류 구간을 읽고 지속 대기 상태에서 스캔 순서를 모델링.

```powershell
python patch_role1_merge.py <패치-전-CSV> role1_main_merge.csv
python verify_merge_gap.py role1_main_merge.csv
```

패치 전 백업은 PC의 `D:\se4nchoi\bridge-handoff-work\role1_main.original.csv` 및
`pivot_arm_sorter.original.gxw`에 있다. 로컬 실행 작업 사본은
`D:\programs\_work\pivot_arm_sorter.gxw`이다.

## 적용 시 주의

라인 STOP 및 outbox pending=0 확인 후 GX 시뮬레이션 접속을 종료하고 쓰기 모드(F2)에서 CSV를 읽는다.
F4 변환 후 기존 프로젝트 경로로 시뮬레이션에 연결한다. 다른 경로의 Save As 사본은
새 Simulator C에 배정될 수 있다. A에 다시 연결만 하면 기존 프로그램이 남을 수 있으므로
Online → Write to PLC에서 MAIN만 선택하고 CPU STOP 상태로 쓴 뒤 RUN으로 복귀한다.

Factory I/O 장면을 초기화할 때 PLC RESET도 함께 수행한다. API RESET은
현재 계약상 `UNCONFIRMED/NO_CONFIRM`을 반환할 수 있어 상태 확인이 필요하다.

## 검증 범위

오프라인 스캔 모델에서 기존 타이머 순서의 간격 붕괴를 재현했고, T250 RST 추가 후
서로 다른 센서 해제 시간을 적용했을 때 0/3/9/12초에 네 배출이 발생하고
최소 간격 3.0초, 동시 배출 없음을 확인했다. 센서를 24초 유지하면 인계는
한 번뿐이다. 이 모델은 GX 런타임을 대신하지 않는다.
GX Works2에서 603스텝 CSV를 읽고 F4 변환, MAIN 쓰기 완료 및 실행 상태를 확인했다.
실제 Simulator A에서도 Factory I/O를 연결하지 않고 출구 센서 입력을 주입했다.
첫 센서를 24초 유지하는 동안 인계는 한 번이었고, 순서대로 센서를 해제하자
0/25.956/29.332/32.524초에 네 배출이 발생했다. 최소 간격 3.192초,
중첩·재트리거 없음. 시험 후 입력을 0으로 복원하고 라인 STOP/RESET을 수행했다.
시험 등급은 0이어서 브리지는 downstream 인계를 건너뛰었다. 이는 PLC 배출
비트의 검증이며 실제 셀 운반이나 등급 전달 완료를 뜻하지 않는다.
실제 라인 수치는 인계 문서의 후속 기록을 참고한다.

합류 앞쪽 감시 센서 X1044/X1054/X1064와 T260~T262 조건은 이번 패치에 포함하지 않았다.
② 재측정 FIFO/ID 승계 및 ③ 포장 미실행 문제는 별도 작업이다.
