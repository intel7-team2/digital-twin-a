# c6→c16 합류 연결부 진단 (2026-12-01 13시)

원본 역할별 씬을 보존하고 별도 진단 씬에서 물리 이송만 비교했다. 관련 벨트는 강제 ON, 다른 액추에이터·공급기는 강제 OFF, 초기 배치된 파란 원자재 4개는 진단 사본에서만 제외했다. 별도 공급기로 파란 원자재를 투입했다. collector는 꺼져 있었으며, 등급 전달·재측정·포장 제어는 이 시험의 검증 범위가 아니다.

| 조건 | 관찰 | 판정 |
|---|---|---|
| 기존 후보, 단일 셀 | c6 끝단에서 셀이 걸림 | 문제 재현 |
| 세로 FreeRoller (213,8,228)만 제외 | 단일 셀은 본선으로 통과. 4초 간격 반복에서는 VS11 ID 5개, 합류부 아래 낙하 셀 관찰 | 이것만으로 부족 |
| 롤러 제외 + Aligner3 (201,8,226), ① 진입 | VS11 ID 3599~3604 여섯 개 통과, 해당 시험에서 낙하·지속 걸림 미관찰 | 후보에 반영 |
| 같은 보완, 복귀 c2 진입 | VS11 ID 3841~3846 여섯 개 통과했으나 일시 정체 후 뭉쳐서 나옴 | 복귀 경로 안정화 미완료 |
| 위 조건에서 c6 길이·위치 변경 | 4083~4088 통과, 간격 불균일 지속 | 개선 증거 없어 미채택 |
| 정렬 휠 (215,8,222)까지 제외 | 접속부에서 여러 셀이 걸림·겹침. 시험 중단 | 미채택, 휠 유지 |

① 진입 계측 시각은 모니터 시작 후 48.06/52.19/56.11/60.23/64.15/69.58초다. 복귀 경로는 43.54/46.66/59.53/66.17/67.07/68.08초로, 4초 투입 간격이 유지되지 않았다. 순서가 확인된 이 표본만으로 임의 유입·혼합 운전의 추월 없음이나 장기 안정성을 보장하지 않는다.

## 재현과 적용 범위

후보 생성:

```powershell
python factoryio/tools/merge_line.py --source-ref b1e4f4b --clear-merge-seam --guide-merge-entry --output factoryio/scenes/line_2a_packout_candidate.factoryio --config bridge/config/line_2a_packout_candidate.toml
```

`--clear-merge-seam`과 `--guide-merge-entry`는 선택 옵션이다. 기본 병합과 원본 씬은 보존한다. 후보 변경은 세로 FreeRoller 1개 제외 + Aligner3 1개 추가이며, PLC·Modbus I/O 매핑은 기존 후보와 같다. c6 길이와 인접 WheelAligner는 유지한다.

시험 씬의 원본은 `b1e4f4b` 기준이다. 작업 중 원격에 추가된 `043b5a2`는 역할① 단독 프로젝트·씬 변경이며 그 이력을 보존해 합쳤다. 해당 씬은 끝단 벨트 삭제·센서 추가 등 차이가 있으므로 이 통합 후보와 동등하다고 보지 않는다. `--source-ref`로 세 원본 씬 버전을 고정했으며, 최신 담당자 원본을 통합하려면 별도 재병합·재검증한다. 실행 중인 A는 계속 검증한 603스텝 패치 사본이다.

반복 진단 사본 생성 (원본과 다른 출력 경로 필수):

```powershell
python factoryio/tools/diagnose_merge_transfer.py --entry role1 --count 6 --interval 4 --output <별도-진단-사본.factoryio>
python factoryio/tools/diagnose_merge_transfer.py --entry return --count 6 --interval 4 --output <별도-복귀-진단-사본.factoryio>
```

진단 사본을 Factory I/O에 열고 운전하면 선택 벨트가 PLC 출력과 무관하게 강제 구동된다. 전체 라인 운전에 사용하지 않는다. 비전 통과는 후보 브리지의 D2030을 읽어 확인했고 운영 DB는 쓰지 않았다. 실제 로컬 시험 사본·계측 결과는 `D:\se4nchoi\bridge-handoff-work\`에 있다. `role1-entry-six-result.json`, `return-before-gap-result.json`이 채택 조건의 계측 결과다.

다음 우선 작업은 복귀 c2→c6→c16에서 셀이 걸리는 지점의 연속 관찰과 정렬·간격 제어다. 그 뒤 ① 진입과 복귀가 섞이는 조건을 시험해야 한다. 이 보완으로 측정기부터 포장까지의 전체 이송이나 논리 ID·DB 연계가 해결됐다고 보고하지 않는다.
