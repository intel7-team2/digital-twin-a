param(
    [ValidateRange(320, 3840)][int]$Width = 800,
    [ValidateRange(240, 2160)][int]$Height = 480
)

# Cellect 2A GP-Pro EX 배경 화면 8장 + 배치표(layout.csv).
# 배경 PNG에는 칸·라벨·단위만 그린다. 값·상태·알람은 layout.csv의 자리에 GP-Pro EX 표시기·램프·스위치로 올린다.
# 공통 틀 (800×480 기준): 상태 줄 0–36 · 알람 배너 36–80 · 본문 88–396 · 메뉴·STOP 404–476
# 색: 정상은 회색, 색은 알람·이상에만 (docs/hmi/ux-review.md §3·§4). STOP만 상시 빨강.

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

# 대비: text/panel 14:1, muted/panel 6.4:1, muted/background 4.5:1, border/panel 3.7:1
$theme = @{
    background = '#BFC4C1'; panel = '#E4E7E5'; border = '#6F7773'
    text = '#161B19'; muted = '#4B524F'; stop = '#B3261E'; stopText = '#FFFFFF'
    tray = '#D3D7D5'; tile = '#EEF0EF'; active = '#FFFFFF'; ink = '#161B19'; dot = '#7D8581'
    bar = '#2F3432'; barText = '#F2F3F2'; barMuted = '#BFC5C2'
}
$menu = [ordered]@{ B100 = '메인'; B200 = '설비'; B300 = '검사·분류'; B400 = '포장·인계'; B500 = '알람' }
$screens = [ordered]@{
    B100 = '메인 운전'; B200 = '설비 관제'; B210 = '검사기 상세'; B220 = '보조 설비 상세'
    B300 = '검사·분류'; B400 = '포장·인계'; B500 = '알람'; B510 = '판정 기준'
}
$parent = @{ B210 = 'B200'; B220 = 'B200'; B510 = 'B500' }
$layout = [Collections.Generic.List[object]]::new()

# ---------- drawing primitives ----------
function Brush($color) { [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($color)) }

function Rectangle($x, $y, $w, $h, $fill) {
    $b = Brush $fill
    try { $graphics.FillRectangle($b, [single]$x, [single]$y, [single]$w, [single]$h) } finally { $b.Dispose() }
}

function Dot($x, $y, $d, $fill) {
    $b = Brush $fill
    try { $graphics.FillEllipse($b, [single]$x, [single]$y, [single]$d, [single]$d) } finally { $b.Dispose() }
}

function Font($size, [switch]$Bold) {
    $style = if ($Bold) { [Drawing.FontStyle]::Bold } else { [Drawing.FontStyle]::Regular }
    [Drawing.Font]::new('Malgun Gothic', [single]$size, $style, [Drawing.GraphicsUnit]::Pixel)
}

function Text($value, $x, $y, $size = 13, $color = $theme.muted, [switch]$Bold) {
    $f = Font $size -Bold:$Bold; $b = Brush $color
    try { $graphics.DrawString($value, $f, $b, [single]$x, [single]$y) } finally { $b.Dispose(); $f.Dispose() }
}

function AlignedText($value, $x, $y, $w, $h, $size, $color, $align = 'Center', [switch]$Bold) {
    $f = Font $size -Bold:$Bold; $b = Brush $color
    $fmt = [Drawing.StringFormat]::new(); $fmt.Alignment = $align; $fmt.LineAlignment = 'Center'
    try { $graphics.DrawString($value, $f, $b, [Drawing.RectangleF]::new($x, $y, $w, $h), $fmt) }
    finally { $b.Dispose(); $f.Dispose(); $fmt.Dispose() }
}

function Box($x, $y, $w, $h, $fill = $theme.panel, $edge = $theme.border, $line = 1) {
    Rectangle $x $y $w $h $edge
    Rectangle ($x+$line) ($y+$line) ($w-2*$line) ($h-2*$line) $fill
}

# ---------- layout records (written to layout.csv) ----------
function Record($kind, $name, $x, $y, $w, $h, $font, $symbol, $note) {
    $layout.Add([pscustomobject]@{
        screen = $script:current; kind = $kind; name = $name
        x = $x; y = $y; w = $w; h = $h; font_px = $font; symbol = $symbol; note = $note
    })
}

# 값 자리: 비워 두고 단위만 오른쪽 끝에. 표시기는 (x, y, w, h)에 글자 크기 font_px로 올린다 (오른쪽 단위 칸은 비워 둠).
function Slot($name, $x, $y, $w, $h, $font, $symbol = '', $unit = '', $note = '') {
    if ($unit) {
        $us = [Math]::Max(13, [Math]::Round($font * 0.5))
        AlignedText $unit $x $y $w $h $us $theme.muted 'Far'
    }
    $parts = @($unit, $note) | Where-Object { $_ }
    $memo = $parts -join ' · '
    Record 'value' $name $x $y $w $h $font $symbol $memo
}

# 상태 램프 자리: 회색 칸. GP-Pro EX 램프가 상태색을 칠한다.
function Lamp($name, $x, $y, $w, $h, $symbol = '', $note = '') {
    Record 'lamp' $name $x $y $w $h '' $symbol $note
}

function Button($name, $label, $x, $y, $w, $h, $size = 16, $note = '', [switch]$Active) {
    if ($Active) { Box $x $y $w $h $theme.active $theme.ink 2 }
    else { Box $x $y $w $h $theme.tile $theme.border 1 }
    AlignedText $label $x $y $w $h $size $theme.text 'Center' -Bold
    Record 'switch' $name $x $y $w $h $size '' $note
}

function Label($value, $x, $y) { Text $value $x $y 13 $theme.muted }
function Heading($value, $x, $y) { Text $value $x $y 15 $theme.text -Bold }

# ---------- common frame ----------
function DrawFrame($key, $title) {
    Rectangle 0 0 800 36 $theme.bar
    Text '2A' 12 8 16 $theme.barText -Bold
    Text $title 40 9 15 $theme.barText -Bold
    foreach ($f in @(@('모드', 196, 'mode'), @('회차', 300, 'run_id'))) {
        Text $f[0] $f[1] 10 13 $theme.barMuted
        Slot $f[2] ($f[1] + 32) 6 64 24 14 $f[2]
    }
    foreach ($l in @(@('PLC', 420, 452, 'plc_link'), @('브리지', 478, 526, 'bridge_link'), @('DB', 554, 582, 'db_link'))) {
        Text $l[0] $l[1] 10 13 $theme.barMuted
        Dot $l[2] 13 11 $theme.dot
        Lamp $l[3] $l[2] 13 11 11 $l[3] '정상 초록 · 끊김 빨강 + 시각'
    }
    Slot 'clock' 640 6 80 24 15 '' '' 'HH:MM:SS'
    Slot 'user' 728 6 60 24 13 '' '' '운전자 · 감독자 · 정비'

    Rectangle 0 36 800 44 $theme.tray
    Rectangle 0 79 800 1 $theme.border
    Record 'alarm_banner' 'alarm_banner' 8 40 540 36 15 'active_alarms' '최신 미확인 알람 1건 · 1st 표시 · 우선순위색 + 모양 · 없으면 회색 "알람 없음"'
    Button 'buzzer_stop' '부저 정지' 556 40 114 36 14 '부저만 끔'
    Button 'alarm_ack' '알람 확인' 678 40 114 36 14 '선택 알람 확인 (해제 아님)'

    $active = if ($parent.ContainsKey($key)) { $parent[$key] } else { $key }
    $i = 0
    foreach ($entry in $menu.GetEnumerator()) {
        Button ('menu_' + $entry.Key) $entry.Value (8 + $i * 114) 408 108 60 16 ('→ ' + $entry.Key) -Active:($entry.Key -eq $active)
        $i++
    }
    Button 'reset' 'RESET' 580 408 88 60 15 '확인 창 → 리셋 (자동 재시작 없음)'
    Rectangle 676 406 116 64 $theme.stop
    $pen = [Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml($theme.stopText), 2)
    try { $graphics.DrawRectangle($pen, 681, 411, 106, 54) } finally { $pen.Dispose() }
    AlignedText 'STOP' 676 406 116 64 22 $theme.stopText 'Center' -Bold
    Record 'switch' 'stop' 676 406 116 64 22 '' '모든 화면 같은 자리 · 1번 터치 · 확인 창 없음. 정지 중에는 같은 자리에 START (확인 창 → 시작)'
}

function BackButton($target, $label) {
    Button ('back_' + $target) ('← ' + $label) 8 88 104 44 15 ('→ ' + $target)
}

# ---------- screens ----------
function DrawMain {
    Box 8 88 200 96
    Label '라인' 20 96
    Slot 'line_state' 20 114 176 42 34 'line_running' '' '운전 · 정지 · 이상 · 비상'
    Slot 'line_since' 20 158 176 20 13 '' '' '시작 HH:MM · 경과'
    $kpi = @(@('투입', 'cells_entered', '셀'), @('합격률', 'pass_rate', '%'), @('재검 대기', 'retest_waiting', '셀'), @('완료 Kit', 'kit_completed', 'Kit'))
    for ($i = 0; $i -lt $kpi.Count; $i++) {
        $x = 216 + 146 * $i
        Box $x 88 138 96
        Label $kpi[$i][0] ($x + 12) 96
        Slot $kpi[$i][1] ($x + 12) 118 114 52 32 $kpi[$i][1] $kpi[$i][2]
    }

    Box 8 192 784 136 $theme.tray
    Heading '공정' 20 198
    AlignedText '칸 = 상태 · 숫자 = 대기 셀 · 누르면 상세' 400 196 380 24 13 $theme.muted 'Far'
    $codes = @('IN','VIS1','VIS2','T1','T2','T3','T4','IDC','SORT','A·B·C','BOX','OUT')
    $syms = @('station_in_state','station_vis1_state','station_vis2_state','station_t1_state','station_t2_state','station_t3_state','station_t4_state','station_idc_state','station_sort_state','station_la_state','station_box_state','station_out_state')
    $target = @('B220','B220','B220','B210','B210','B210','B210','B220','B220','B400','B400','B400')
    for ($i = 0; $i -lt $codes.Count; $i++) {
        $x = 19 + 64 * $i
        if ($i -lt $codes.Count - 1) { Rectangle ($x + 58) 251 6 2 $theme.border }
        Box $x 224 58 56 $theme.tile
        AlignedText $codes[$i] $x 226 58 24 15 $theme.text 'Center' -Bold
        Lamp ('tile_' + $codes[$i]) $x 224 58 56 $syms[$i] ('정상 회색 · 이상 우선순위색 + 모양 · 터치 → ' + $target[$i])
        Slot ('wait_' + $codes[$i]) ($x + 4) 252 50 24 15 '' '' '대기 셀 수 (가운데 정렬)'
    }
    Box 147 290 122 32 $theme.tile
    AlignedText 'RJ1  외관 NG' 147 290 122 32 14 $theme.text 'Center' -Bold
    Lamp 'tile_RJ1' 147 290 122 32 '' '배출 수 · 터치 → B220'
    Box 275 290 250 32 $theme.tile
    Text 'RT  재검' 287 296 14 $theme.text -Bold
    Slot 'wait_RT' 440 293 76 26 15 'retest_waiting' '' '대기'
    Lamp 'tile_RT' 275 290 250 32 'station_rt_state' 'PASS → 합류 · NG → RJ2 · 터치 → B210'
    Box 531 290 122 32 $theme.tile
    AlignedText 'RJ2  최종 NG' 531 290 122 32 14 $theme.text 'Center' -Bold
    Lamp 'tile_RJ2' 531 290 122 32 '' '배출 수 · 터치 → B220'

    Box 8 336 784 60
    Label '현재 예외' 20 344
    Slot 'first_out' 20 362 760 28 18 '' '' '가장 먼저 난 원인 1건 (1st). 없으면 비움'
}

function DrawEquipment {
    Heading '검사기' 8 88
    $testers = @('T1', 'T2', 'T3', 'T4', 'RT')
    for ($i = 0; $i -lt $testers.Count; $i++) {
        $x = 8 + 158 * $i
        Box $x 110 150 142
        Text $testers[$i] ($x + 12) 114 24 $theme.text -Bold
        Text $(if ($i -eq 4) { '재검' } else { 'OCV · IR' }) ($x + 64) 124 13 $theme.muted
        Rectangle ($x + 12) 152 126 26 $theme.tile
        Lamp ('state_' + $testers[$i]) ($x + 12) 152 126 26 ('station_' + $testers[$i].ToLower() + '_state') '상태 문구 + 색'
        Label '현재 셀' ($x + 12) 184
        Slot ('cell_' + $testers[$i]) ($x + 64) 182 76 22 14
        Label '최근 판정' ($x + 12) 214
        Slot ('result_' + $testers[$i]) ($x + 76) 208 64 32 20
        Record 'switch' ('card_' + $testers[$i]) $x 110 150 142 '' '' '→ B210 (이 검사기 선택)'
    }
    Heading '보조 설비' 8 262
    $groups = @(@('비전 · 식별', 'IN · VIS1 · VIS2 · IDC'), @('이송 · 분류', 'SORT · LA · LB · LC'), @('포장 · 배출', 'BOX · OUT · RJ1 · RJ2'))
    for ($i = 0; $i -lt $groups.Count; $i++) {
        $x = 8 + 264 * $i
        Box $x 284 256 112
        Heading $groups[$i][0] ($x + 12) 290
        Text $groups[$i][1] ($x + 12) 312 13 $theme.muted
        Rectangle ($x + 12) 334 232 26 $theme.tile
        Lamp ('group_' + $i) ($x + 12) 334 232 26 '' '묶음에서 가장 나쁜 상태'
        Slot ('group_issue_' + $i) ($x + 12) 366 232 22 14 '' '' '이상 설비 이름'
        Record 'switch' ('group_card_' + $i) $x 284 256 112 '' '' '→ B220 (이 묶음 선택)'
    }
}

function DrawTester {
    BackButton 'B200' '설비'
    $testers = @('T1', 'T2', 'T3', 'T4', 'RT')
    for ($i = 0; $i -lt $testers.Count; $i++) {
        Button ('select_' + $testers[$i]) $testers[$i] (120 + 136 * $i) 88 128 44 17 '검사기 선택 (선택된 것은 흰 바탕 + 굵은 테두리)'
    }
    Box 8 140 784 60
    foreach ($r in @(@('설비 상태', 20, 'tester_state', 180), @('Cell ID', 220, 'tester_cell', 200), @('검사 시도', 440, 'inspection_attempt', 140), @('최근 관측', 600, 'tester_observed', 180))) {
        Label $r[0] $r[1] 146
        Slot $r[2] $r[1] 164 $r[3] 30 18 $r[2]
    }
    $read = @(@('개방 전압 · OCV', 'ocv_mv', 'V', 'mV → V 소수 3자리'), @('내부 저항 · IR', 'ir_mohm', 'mΩ', '소수 1자리'), @('판정', 'electrical_result', '', 'A · B · C · 재검 · NG'))
    for ($i = 0; $i -lt 3; $i++) {
        $x = 8 + 264 * $i
        Box $x 208 256 92
        Label $read[$i][0] ($x + 12) 216
        Slot $read[$i][1] ($x + 12) 234 232 44 32 $read[$i][1] $read[$i][2] $read[$i][3]
        if ($i -lt 2) {
            Rectangle ($x + 12) 284 232 8 $theme.tray
            Record 'value' ($read[$i][1] + '_range') ($x + 12) 284 232 8 '' $read[$i][1] '합격 범위 막대: 회색 띠 안에 현재 값, 벗어나면 그 부분만 색'
        }
    }
    Box 8 308 476 88
    Heading '재검 이력' 20 314
    $hist = @('1차 판정', '재검 사유', '최종 판정')
    for ($i = 0; $i -lt 3; $i++) {
        Label $hist[$i] (20 + 152 * $i) 340
        Slot ('rt_' + $i) (20 + 152 * $i) 358 144 30 18
    }
    Box 492 308 300 88
    Heading '이 검사기 알람' 504 314
    Slot 'tester_alarm' 504 340 276 48 15 '' '' '최대 2건'
}

function DrawAuxiliary {
    BackButton 'B200' '설비'
    $groups = @('비전 · 식별', '이송 · 분류', '포장 · 배출')
    for ($i = 0; $i -lt 3; $i++) { Button ('select_group_' + $i) $groups[$i] (120 + 226 * $i) 88 218 44 15 '묶음 선택' }
    Box 8 140 784 60
    foreach ($r in @(@('선택 설비', 20, 'aux_station'), @('관측 상태', 284, 'aux_state'), @('최근 관측', 548, 'aux_observed'))) {
        Label $r[0] $r[1] 146
        Slot $r[2] $r[1] 164 240 30 18 $r[2]
    }
    $sections = @(
        @('입고 · 비전', 'IN · VIS1 · VIS2 · IDC', '감지 / Cell ID'),
        @('이송 · 분류', 'SORT · LA · LB · LC', '목표 레인 / 실제 레인'),
        @('포장 · 인계', 'BOX · OUT', '슬롯 / 인계 단계'),
        @('불량 배출', 'RJ1 · RJ2', '배출 확인')
    )
    for ($i = 0; $i -lt 4; $i++) {
        $x = 8 + ($i % 2) * 396
        $y = 208 + [Math]::Floor($i / 2) * 96
        Box $x $y 388 88
        Heading $sections[$i][0] ($x + 12) ($y + 8)
        Text $sections[$i][1] ($x + 130) ($y + 10) 13 $theme.muted
        Label $sections[$i][2] ($x + 12) ($y + 36)
        Slot ('aux_' + $i) ($x + 12) ($y + 52) 364 30 18
    }
}

function DrawInspection {
    Box 8 88 784 60
    foreach ($r in @(@('Cell ID', 20, 'cell_id', 300, 20), @('LOT', 340, 'lot_id', 200, 18), @('외관 판정', 560, 'appearance_result', 220, 18))) {
        Label $r[0] $r[1] 94
        Slot $r[2] $r[1] 112 $r[3] 30 $r[4] $r[2]
    }
    $stages = @('1차 전기검사', 'RT 재검')
    for ($i = 0; $i -lt 2; $i++) {
        $x = 8 + 264 * $i
        Box $x 156 256 140
        Heading $stages[$i] ($x + 12) 162
        Label 'OCV' ($x + 12) 188
        Slot "ocv_$i" ($x + 12) 204 112 34 24 'ocv_mv' 'V'
        Label 'IR' ($x + 132) 188
        Slot "ir_$i" ($x + 132) 204 112 34 24 'ir_mohm' 'mΩ'
        Rectangle ($x + 12) 246 232 1 $theme.border
        Label '판정' ($x + 12) 254
        Slot "result_$i" ($x + 12) 270 232 24 16 'electrical_result'
    }
    Box 536 156 256 140 $theme.active $theme.ink 2
    Heading '최종 판정' 548 162
    Slot 'final_result' 548 186 232 50 34 '' '' 'A · B · C · NG'
    Label '재검 사유' 548 254
    Slot 'retest_reason' 548 270 232 24 16
    Box 8 304 784 92
    Label '등급' 20 312
    Slot 'electrical_group' 20 332 300 52 32 'electrical_group'
    Text '→' 380 340 30 $theme.muted
    Label '레인' 440 312
    Slot 'lane_confirmed' 440 332 300 52 32 '' '' '목표와 다르면 이상색'
}

function DrawPacking {
    $lanes = @(@('A · LA', 'lane_a_occupancy'), @('B · LB', 'lane_b_occupancy'), @('C · LC', 'lane_c_occupancy'))
    for ($i = 0; $i -lt 3; $i++) {
        $x = 8 + 264 * $i
        Box $x 88 256 76
        Heading $lanes[$i][0] ($x + 12) 94
        Slot $lanes[$i][1] ($x + 120) 92 124 40 24 $lanes[$i][1] '셀'
        Rectangle ($x + 12) 140 232 14 $theme.tray
        Record 'value' ($lanes[$i][1] + '_bar') ($x + 12) 140 232 14 '' $lanes[$i][1] '대기량 막대 (가득 참 = 이상색)'
    }
    Box 8 172 784 120
    Heading 'Kit' 20 178
    Label 'Kit ID' 70 180
    Slot 'kit_id' 120 174 240 26 16 'kit_id'
    Label '등급 / 구성' 520 180
    Slot 'kit_state' 600 174 180 26 15 'kit_slots'
    for ($i = 0; $i -lt 4; $i++) {
        $x = 20 + 192 * $i
        Box $x 206 184 78 $theme.tile
        Label ('슬롯 {0}' -f ($i + 1)) ($x + 10) 212
        Slot "slot_$i" ($x + 10) 232 164 44 16 'kit_slots' '' 'Cell ID · 등급'
        Record 'switch' "slot_card_$i" $x 206 184 78 '' '' '→ B300 (이 셀)'
    }
    Heading '팩 라인 인계' 8 300
    $steps = @('포장 완료', '인계 요청', '출구 통과', '수신 확인')
    for ($i = 0; $i -lt 4; $i++) {
        $x = 8 + 198 * $i
        if ($i -lt 3) { Rectangle ($x + 180) 356 18 6 $theme.border }
        Box $x 322 180 74 $theme.tile
        Text ('{0}' -f ($i + 1)) ($x + 10) 328 15 $theme.muted -Bold
        Heading $steps[$i] ($x + 30) 328
        Lamp "handoff_$i" $x 322 180 74 'kit_handoff_state' '지난 단계 진한 회색 · 지금 단계 흰 바탕 + 굵은 테두리 · 지연 이상색'
        Slot "handoff_time_$i" ($x + 10) 356 160 30 15 '' '' 'HH:MM:SS'
    }
}

function DrawAlarms {
    Box 8 88 640 48
    foreach ($s in @(@('열린 알람', 20, 'active_alarms'), @('미확인', 230, 'unacked_alarms'), @('LOT 보류', 440, 'lot_hold'))) {
        Label $s[0] $s[1] 104
        Slot $s[2] ($s[1] + 76) 94 110 36 22 $s[2]
    }
    Button 'to_B510' '판정 기준' 656 88 136 48 15 '→ B510'
    Box 8 144 520 252
    foreach ($c in @(@('우선순위', 20), @('발생', 110), @('설비', 190), @('내용', 270))) { Label $c[0] $c[1] 150 }
    Rectangle 16 170 504 1 $theme.border
    Record 'alarm_list' 'alarm_list' 16 172 504 216 15 'active_alarms' '행 43 px × 5행 · 우선순위·시각순 · 미확인 점멸 · 1st 표시 · 행 터치 = 선택'
    Box 536 144 256 252
    Heading '선택한 알람' 548 150
    Label '상태' 548 176
    Slot 'alarm_state' 548 192 232 26 15 '' '' '발생·미확인 / 확인 / 해제'
    Label '원인' 548 222
    Slot 'alarm_cause' 548 238 232 44 15
    Label '조치' 548 286
    Slot 'alarm_action' 548 302 232 36 15 '' '' 'docs/hmi/alarms.csv'
    Button 'alarm_goto' '해당 설비로' 548 344 232 44 15 '→ B210 / B220'
}

function DrawCriteria {
    BackButton 'B500' '알람'
    Box 120 88 672 44
    Label '적용 기준 버전' 132 101
    Slot 'criteria_revision' 240 94 300 32 16 'criteria_revision'
    AlignedText '감독자만 변경' 560 88 220 44 13 $theme.muted 'Far'
    $row1 = @(@('OCV 하한', 'ocv_min', 'V'), @('OCV 상한', 'ocv_max', 'V'), @('IR 상한', 'ir_max', 'mΩ'))
    for ($i = 0; $i -lt 3; $i++) {
        $x = 8 + 264 * $i
        Box $x 140 256 84
        Label $row1[$i][0] ($x + 12) 148
        Slot $row1[$i][1] ($x + 12) 166 232 50 28 $row1[$i][1] $row1[$i][2]
    }
    Box 8 232 784 76
    Label 'A / B 경계' 20 240
    Slot 'grade_ab' 20 256 360 46 28 '' 'V'
    Label 'B / C 경계' 412 240
    Slot 'grade_bc' 412 256 360 46 28 '' 'V'
    $row3 = @(@('LOT 보류 기준', 'lot_hold_limit', '건'), @('재검 한도', 'retest_limit', '회'))
    for ($i = 0; $i -lt 2; $i++) {
        $x = 8 + 396 * $i
        Box $x 316 388 80
        Label $row3[$i][0] ($x + 12) 324
        Slot $row3[$i][1] ($x + 12) 340 364 50 28 $row3[$i][1] $row3[$i][2]
    }
}

# ---------- window screens (팝업). 좌표는 창 안 기준, 창 위치는 $windows의 at ----------
# W900 비상정지: 어느 화면이든 전면으로. 닫기 버튼 없음. 정지 자체는 안전 회로가 하고 HMI는 표시만 (ux-review.md §3).
function DrawEstop {
    Rectangle 0 0 800 480 $theme.stop
    Rectangle 12 12 776 456 $theme.background
    Box 48 40 704 330 $theme.panel $theme.stop 3
    $pts = 0..7 | ForEach-Object {
        $a = [Math]::PI / 8 + $_ * [Math]::PI / 4
        [Drawing.PointF]::new([single](120 + 52 * [Math]::Cos($a)), [single](124 + 52 * [Math]::Sin($a)))
    }
    $b = Brush $theme.stop
    try { $graphics.FillPolygon($b, [Drawing.PointF[]]$pts) } finally { $b.Dispose() }
    AlignedText 'STOP' 68 104 104 40 20 $theme.stopText 'Center' -Bold
    Text '비상정지' 196 70 34 $theme.text -Bold
    Slot 'estop_state' 196 116 520 40 24 'estop_observed' '' '작동 중 (빨강 점멸) → 해제되면 "해제됨 · 복구 대기" (노랑)'
    Rectangle 72 192 656 1 $theme.border
    Label '눌린 위치' 72 204
    Slot 'estop_where' 72 222 300 32 18 '' '' '조작반 / 현장 + 스테이션'
    Label '작동 시각' 400 204
    Slot 'estop_at' 400 222 160 32 18 '' '' 'HH:MM:SS'
    Label '경과' 584 204
    Slot 'estop_elapsed' 584 222 140 32 18 '' '' '분:초'
    Heading '복구 순서' 72 270
    $steps = @('현장 안전 확인', '비상정지 버튼 해제', 'RESET → START')
    Text '자동 재시작 없음' 528 326 13 $theme.muted
    for ($i = 0; $i -lt 3; $i++) {
        Text ('{0}' -f ($i + 1)) (72 + 216 * $i) 300 22 $theme.stop -Bold
        Text $steps[$i] (96 + 216 * $i) 304 15 $theme.text
        Lamp ("estop_step_$i") (68 + 216 * $i) 296 208 40 '' '지금 할 단계만 흰 바탕 + 굵은 테두리'
    }
    Button 'estop_buzzer' '부저 정지' 48 388 200 64 18 '부저만 끔'
    Button 'estop_reset' 'RESET' 552 388 200 64 18 '비상정지 해제 후에만 활성 · 확인 창(W910) → 리셋. 리셋 성공 시 창 닫힘'
    Record 'window' 'W900' 0 0 800 480 '' 'estop_observed' '전면 창. estop_observed = 1이면 모든 화면에서 열림. 닫기 버튼 없음. 테두리 빨강은 미확인 동안 1 Hz 점멸 (PLC 점멸 비트)'
}

# W910 확인 창: START · RESET · 기준 변경 전에. 조건이 하나라도 ✗이면 확인 버튼 비활성 + 이유 표시.
function DrawConfirm {
    Box 0 0 480 300 $theme.panel $theme.ink 2
    Rectangle 2 2 476 46 $theme.bar
    Slot 'confirm_title' 16 8 448 32 18 '' '' '"START 확인" · "RESET 확인" (흰 글자)'
    Label '조건' 16 58
    for ($i = 0; $i -lt 5; $i++) {
        $y = 80 + 30 * $i
        Rectangle 16 ($y + 4) 18 18 $theme.tile
        Lamp ("confirm_ok_$i") 16 ($y + 4) 18 18 '' '✓ 회색 / ✗ 이상색 + ✗ 표시'
        Slot ("confirm_cond_$i") 44 $y 420 26 15 '' '' '예: 비상정지 해제 · PLC 연결 · 상 알람 없음 · 검사기 준비 · 판정 기준 적용됨'
    }
    Button 'confirm_cancel' '취소' 16 236 160 52 17 '창 닫기, 명령 없음'
    Button 'confirm_ok' '확인' 296 236 168 52 17 '조건이 모두 ✓일 때만 활성. 누르면 명령 전송 → 상태 줄에 "START 요청 중…"' -Active
}

$windows = [ordered]@{
    W900 = @{ w = 800; h = 480; at = '0, 0'; draw = { DrawEstop } }
    W910 = @{ w = 480; h = 300; at = '160, 90'; draw = { DrawConfirm } }
}

# ---------- render ----------
$scale = [Math]::Min($Width/800.0, $Height/480.0)
foreach ($screen in $screens.GetEnumerator()) {
    $script:current = $screen.Key
    $bitmap = [Drawing.Bitmap]::new($Width, $Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([Drawing.ColorTranslator]::FromHtml($theme.background))
        $graphics.TranslateTransform([single](($Width-800*$scale)/2),[single](($Height-480*$scale)/2))
        $graphics.ScaleTransform([single]$scale,[single]$scale)
        $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
        DrawFrame $screen.Key $screen.Value
        switch ($screen.Key) {
            B100 { DrawMain }
            B200 { DrawEquipment }
            B210 { DrawTester }
            B220 { DrawAuxiliary }
            B300 { DrawInspection }
            B400 { DrawPacking }
            B500 { DrawAlarms }
            B510 { DrawCriteria }
        }
        $bitmap.Save((Join-Path $PSScriptRoot ($screen.Key+'.png')), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

foreach ($win in $windows.GetEnumerator()) {
    $script:current = $win.Key
    $spec = $win.Value
    $bitmap = [Drawing.Bitmap]::new([int][Math]::Round($spec.w * $scale), [int][Math]::Round($spec.h * $scale))
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([Drawing.ColorTranslator]::FromHtml($theme.background))
        $graphics.ScaleTransform([single]$scale, [single]$scale)
        $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
        & $spec.draw
        Record 'window_at' $win.Key 0 0 $spec.w $spec.h '' '' ('창 위치 (x, y) = ' + $spec.at + ' (800×480 기준)')
        $bitmap.Save((Join-Path $PSScriptRoot ($win.Key+'.png')), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

# 배치표: 800×480 기준 좌표 (W9xx는 창 안 기준). 다른 해상도로 그렸으면 같은 비율로 늘린다.
$layout | Export-Csv -Path (Join-Path $PSScriptRoot 'layout.csv') -Encoding utf8BOM
'{0} screens, {1} windows, {2} layout rows' -f $screens.Count, $windows.Count, $layout.Count
