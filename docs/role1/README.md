# 역할① 투입 · 분배 · 측정기 4대 · 합류 내보내기 (박해준)

2026-12-07 기준.

## 지금 쓰는 파일
| 파일 | 내용 |
|---|---|
| `plc/team_single_cpu/Team_2A.gxw` | **통합 실행 래더.** MAIN = ①, SORTER = ②, PACKOUT = ③ (Q03UDE 한 대) |
| `plc/role1/pivot_arm_sorter.gxw` | ① 단독 래더 (분리 A/B/C 실행용). 비율은 같고 재측정 스토퍼 줄은 없음 |
| `factoryio/scenes/line_2a_packout3.factoryio` | 팀 통합 씬 (①은 측정기 1 출구 비전 위치, 재측정 복귀 스토퍼를 고침) |
| `docs/role1/역할1_IO표.txt` / `.html` | I/O 표 (html은 브라우저로 열면 검색됨) |
| `docs/role1/측정값_생성_정리.md` | 전압·저항 값 만들기와 등급 판정 |
| `docs/role1/중간보고_1201.md` | 12/1 중간보고 (기록용) |

실행 방법은 팀 문서 `docs/final/packout3-integration.md`를 따른다.

## 된 것
- 운전: Start / Stop(NC) / 비상정지(NC) / Reset, 운전 중 M2000
- 투입: Emitter는 운전 중이면 계속 ON (투입 대기는 넣어봤다가 흐름이 꼬여서 뺌)
- 분배: Pivot Arm 4개, 빈 측정기로만 보냄
- 측정: 전압 3.50~3.80 V, 저항 15~60 mΩ를 스톱워치로 만들고 V×R로 등급
  1 A / 2 B / 3 C / 5 재측정 / 9 NG. 비율 재측정 약 4%, NG 약 3%
- 합류 내보내기: 출구 끝에서 대기 → 4대 공용 깃발로 최소 3초 간격
- 재측정 복귀 스토퍼 (12/7): 돌아온 재측정 셀과 측정기 4 셀이 합류에서 안 겹치게
- 셀 ID: 출구 비전 4개가 D24n0에 씀, 브리지가 ID 기준으로 ②에 등급 전달

## 남은 것 (① 몫 아님 포함)
- 2F 씬(`line_2a_packout4_2f`) 합칠 때 스토퍼·센서 같이 넣기
- ② 재측정 값(D2588~D2592)이 생기면 돌아온 셀도 새 등급을 받음. 지금은 NG
- 판정 기준 K 숫자 → D2200번대 (HMI에서 바꾸게 하려면)

## 예전 방식 (지금은 안 씀)
- `plc/role1/role1_mxopc_tags.csv`, `factoryio/scenes/role1_pivot_arm_sorter.factoryio`:
  11월 단독 시험 때 MX OPC Server + Factory I/O OPC Client로 돌리던 것. 통합 후엔 브리지(Modbus)를 씀.
- `plc/role1/patches/2026-12-01-merge/`: 12/1 검토용 사본 (0.7초 타이머 들어간 판). 정식본 아님.
