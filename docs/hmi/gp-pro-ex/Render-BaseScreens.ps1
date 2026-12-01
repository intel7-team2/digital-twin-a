param(
    [ValidateRange(320, 3840)][int]$Width = 800,
    [ValidateRange(240, 2160)][int]$Height = 480
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$theme = @{
    background = '#0B1421'; panel = '#142438'; border = '#34516B'
    text = '#EFF5FF'; muted = '#A6B7CE'; cyan = '#66D8EE'; amber = '#F7C875'
    tray = '#101D2D'; tile = '#1B2E43'; link = '#153C4C'; linkBorder = '#428298'
}
$menu = [ordered]@{ B100 = '메인'; B200 = '설비'; B300 = '검사·분류'; B400 = '포장·인계'; B500 = '알람' }
$screens = [ordered]@{
    B100 = '메인 운전'; B200 = '설비 관제'; B210 = '검사기 상세'; B220 = '보조 설비 상세'
    B300 = '검사·분류'; B400 = '포장·인계'; B500 = '알람'; B510 = '판정 기준 조회'
}

function Rectangle($x, $y, $w, $h, $fill) {
    $brush = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($fill))
    try { $graphics.FillRectangle($brush, [single]$x, [single]$y, [single]$w, [single]$h) }
    finally { $brush.Dispose() }
}

function TextLine($value, $x, $y, $size = 13, $color = $theme.text, [switch]$Bold) {
    $style = if ($Bold) { [Drawing.FontStyle]::Bold } else { [Drawing.FontStyle]::Regular }
    $font = [Drawing.Font]::new('Malgun Gothic', [single]$size, $style, [Drawing.GraphicsUnit]::Pixel)
    $brush = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml($color))
    try { $graphics.DrawString($value, $font, $brush, [single]$x, [single]$y) }
    finally { $brush.Dispose(); $font.Dispose() }
}

function Panel($title, $x, $y, $w, $h) {
    Rectangle $x $y $w $h $theme.border
    Rectangle ($x+1) ($y+1) ($w-2) ($h-2) $theme.panel
    TextLine $title ($x+11) ($y+9) 14 $theme.cyan -Bold
}

function Surface($x, $y, $w, $h, $fill = $theme.panel, $border = $theme.border) {
    Rectangle $x $y $w $h $border
    Rectangle ($x+1) ($y+1) ($w-2) ($h-2) $fill
}

function Readout($label, $value, $x, $y, $w) {
    Surface $x $y $w 61
    TextLine $label ($x+12) ($y+7) 13 $theme.muted
    TextLine $value ($x+12) ($y+26) 20 $theme.text -Bold
}

function Detail($label, $value, $x, $y, $valueSize = 16) {
    TextLine $label $x $y 13 $theme.muted
    TextLine $value $x ($y+22) $valueSize $theme.text -Bold
}

function StatusDot($x, $y) {
    Rectangle $x $y 7 7 '#8193A9'
}

function DrawAlarmLamps {
    Surface 313 13 250 51 $theme.tray
    TextLine '알람 램프 · 미수집' 324 18 13 $theme.muted -Bold
    $labels = @('위험', '주의', '운전')
    for ($i = 0; $i -lt $labels.Count; $i++) {
        $x = 324 + 77*$i
        $brush = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#63768F'))
        try { $graphics.FillEllipse($brush, [single]$x, [single]41, [single]11, [single]11) }
        finally { $brush.Dispose() }
        TextLine $labels[$i] ($x+17) 36 13 $theme.text
    }
}

function DrawMain {
    $metrics = @('투입 셀','재검 대기','완료 Kit','열린 알람')
    for ($i=0; $i -lt $metrics.Count; $i++) {
        Readout $metrics[$i] '미수집' (18 + 193*$i) 298 185
    }

    Surface 18 90 764 198 $theme.tray
    TextLine '공정 흐름' 31 102 17 $theme.text -Bold
    TextLine 'T1–T4 카드로 검사기 상세 열기' 564 104 13 $theme.cyan
    Rectangle 48 187 704 3 $theme.border
    $codes = @('IN','VIS1','VIS2','T1–T4','IDC','SORT','LA–LC','BOX','OUT')
    $labels = @('투입','Cell ID','외관','OCV · IR','ID 확인','특성군','A/B/C','4셀 Kit','팩 인계')
    for ($i=0; $i -lt $codes.Count; $i++) {
        $x = 32 + 82*$i
        if ($i -eq 3) {
            # Preserve the existing transparent switch footprint at x=278..347, y=165..204.
            Surface $x 165 69 39 $theme.link $theme.linkBorder
            Rectangle $x 165 69 2 $theme.cyan
        } else {
            Surface $x 165 69 39 $theme.tile
        }
        TextLine $codes[$i] ($x+6) 174 16 $theme.text -Bold
        TextLine $labels[$i] ($x+6) 208 12 $theme.muted
    }
    Rectangle 227 227 2 11 $theme.border
    Rectangle 310 227 2 11 $theme.border
    Surface 166 237 123 39 $theme.panel
    TextLine 'RJ1  외관 NG' 176 247 13 $theme.amber -Bold
    Surface 300 237 293 39 $theme.panel
    TextLine 'RT  재검' 311 247 14 $theme.text -Bold
    TextLine 'PASS → 합류   ·   NG → RJ2 배출' 381 249 12 $theme.muted

    Surface 18 373 764 47 $theme.tray
    TextLine '운전 조작 미연동' 29 385 15 $theme.amber
    foreach ($action in @(@('START',467),@('STOP',571),@('RESET',675))) {
        Surface $action[1] 380 91 33 '#192635' '#2D4053'
        TextLine $action[0] ($action[1]+15) 387 14 $theme.muted
    }
}

function DrawTester {
    TextLine '검사기 선택 · 미연동' 18 88 13 $theme.muted
    $testers = @('T1', 'T2', 'T3', 'T4', 'RT')
    for ($i=0; $i -lt $testers.Count; $i++) {
        $x = 18 + 154*$i
        Surface $x 110 148 34 $theme.tray
        TextLine $testers[$i] ($x+12) 116 16 $theme.muted -Bold
    }

    Surface 18 154 764 59
    TextLine '설비 상태' 30 162 13 $theme.muted
    TextLine '미수집' 30 179 18 $theme.text -Bold
    TextLine 'Cell ID' 219 162 13 $theme.muted
    TextLine '—' 219 179 18 $theme.text
    TextLine '검사 시도 / 진행률' 565 162 13 $theme.muted
    TextLine '—  /  미연동' 565 180 16 $theme.text

    Readout '개방 전압 · OCV' '— V' 18 223 248
    Readout '내부 저항 · IR' '— mΩ' 276 223 248
    Readout '최근 판정' '미측정' 534 223 248

    Panel '재검 이력' 18 294 474 123
    TextLine '1차 판정' 30 330 13 $theme.muted
    TextLine '재검 사유' 180 330 13 $theme.muted
    TextLine '최종 판정' 330 330 13 $theme.muted
    foreach ($x in @(30, 180, 330)) { TextLine '미수집' $x 354 16 $theme.text }
    Panel '활성 알람' 502 294 280 123
    TextLine '미수집' 515 330 16 $theme.text
}

function DrawEquipment {
    TextLine '검사 스테이션' 18 88 17 $theme.text -Bold
    $testers = @('T1', 'T2', 'T3', 'T4', 'RT')
    for ($i=0; $i -lt $testers.Count; $i++) {
        $x = 18 + 154*$i
        Surface $x 114 148 95
        TextLine $testers[$i] ($x+12) 120 23 $theme.text -Bold
        $role = if ($i -eq 4) { '재검' } else { 'OCV · IR' }
        TextLine $role ($x+12) 149 13 $theme.muted
        StatusDot ($x+13) 181
        TextLine '미수집' ($x+26) 174 14 $theme.muted
    }
    TextLine '보조 설비' 18 225 17 $theme.text -Bold
    $groups = @(@('비전·식별', 'IN · VIS1 · VIS2 · IDC'), @('이송·분류', 'SORT · LA–LC · RJ1 · RJ2'), @('포장·인계', 'BOX · OUT'))
    for ($i=0; $i -lt $groups.Count; $i++) {
        $x = 18 + 258*$i
        Panel $groups[$i][0] $x 250 248 94
        TextLine $groups[$i][1] ($x+12) 285 14 $theme.muted
        TextLine '미수집' ($x+12) 311 15 $theme.text
    }
    Surface 18 356 764 56 $theme.tray
    TextLine '최근 설비 알람' 30 373 16 $theme.text -Bold
    TextLine '미수집' 612 374 15 $theme.muted
}

function DrawAuxiliary {
    Surface 18 91 764 68 $theme.tray
    Detail '선택 설비' '미선택' 30 99 19
    Detail '관측 상태' '미수집' 284 99 19
    Detail '최근 관측' '—' 539 99 19
    $sections = @(
        @('입고·비전','IN · VIS1 · VIS2 · IDC','감지 / Cell ID'),
        @('이송·분류','SORT · LA · LB · LC','목표 / 실제 레인'),
        @('포장·인계','BOX · OUT','슬롯 / 인계 단계'),
        @('불량 배출','RJ1 · RJ2','배출 확인')
    )
    for ($i=0; $i -lt $sections.Count; $i++) {
        $x = 18 + ($i % 2) * 387
        $y = 172 + [Math]::Floor($i / 2) * 123
        Panel $sections[$i][0] $x $y 377 112
        TextLine $sections[$i][1] ($x+12) ($y+36) 15 $theme.text
        TextLine $sections[$i][2] ($x+12) ($y+74) 14 $theme.muted
        TextLine '미수집' ($x+274) ($y+73) 15 $theme.text -Bold
    }
}

function DrawInspection {
    Surface 18 91 764 63 $theme.tray
    Detail 'Cell ID' '—' 30 98
    Detail 'LOT' '—' 420 98
    Detail '외관 판정' '미수집' 615 98

    $stages = @('1차 전기검사', 'RT 재검', '최종 판정')
    for ($i=0; $i -lt $stages.Count; $i++) {
        $x = 18 + 258*$i
        Panel $stages[$i] $x 169 248 157
        if ($i -lt 2) {
            TextLine 'OCV' ($x+12) 209 13 $theme.muted
            TextLine '— V' ($x+12) 228 22 $theme.text -Bold
            TextLine 'IR' ($x+131) 209 13 $theme.muted
            TextLine '— mΩ' ($x+131) 228 22 $theme.text -Bold
            Rectangle ($x+12) 266 224 1 $theme.border
            TextLine '판정 미수집' ($x+12) 282 15 $theme.muted
        } else {
            TextLine '미수집' ($x+12) 213 23 $theme.text -Bold
            Rectangle ($x+12) 266 224 1 $theme.border
            TextLine '재검 사유 미수집' ($x+12) 282 15 $theme.muted
        }
    }
    Surface 18 338 764 75 $theme.tray
    Detail '목표 전기적 특성군' '미수집' 30 349
    TextLine '→' 378 368 18 $theme.muted
    Detail '확인된 진입 레인' '미수집' 420 349
}

function DrawPacking {
    TextLine '특성군별 대기 셀' 18 88 16 $theme.text -Bold
    $lanes = @('A  ·  LA', 'B  ·  LB', 'C  ·  LC')
    for ($i=0; $i -lt $lanes.Count; $i++) {
        $x = 18 + 258*$i
        Surface $x 115 248 52 $theme.tray
        TextLine $lanes[$i] ($x+12) 129 16 $theme.text -Bold
        TextLine '미수집' ($x+155) 130 14 $theme.muted
    }
    Panel 'Kit 구성' 18 179 764 121
    TextLine 'Kit ID —' 127 187 15 $theme.text
    TextLine '특성군 —   /   구성 미수집' 574 188 13 $theme.muted
    for ($i=0; $i -lt 4; $i++) {
        $x = 30 + 187*$i
        Surface $x 221 179 65 $theme.tile
        Detail ('슬롯 {0}' -f ($i+1)) '미수집' ($x+11) 228
    }
    TextLine '팩 라인 인계' 18 313 16 $theme.text -Bold
    $handoff = @('포장 완료', '인계 요청', '출구 통과', '수신 확인')
    Rectangle 70 374 660 3 $theme.border
    for ($i=0; $i -lt $handoff.Count; $i++) {
        $x = 18 + 193*$i
        Surface $x 343 185 70 $theme.tray
        Detail $handoff[$i] '미수집' ($x+11) 351
    }
}

function DrawAlarms {
    Readout '열린 알람' '미수집' 18 91 377
    Readout 'LOT 보류' '미수집' 405 91 377

    Panel '알람 이력' 18 164 442 194
    TextLine '설비 / 원인' 30 202 14 $theme.muted
    TextLine '발생 시각' 226 202 14 $theme.muted
    TextLine '심각도' 362 202 14 $theme.muted
    Rectangle 31 229 416 1 $theme.border
    TextLine '알람 기록 미수집' 30 247 17 $theme.text -Bold
    TextLine '발생 · 확인 · 해제를 구분해 표시' 30 284 13 $theme.muted

    Panel '선택 알람 상세' 470 164 312 194
    Detail '확인 / 원인 해제' '미수집' 482 202
    Detail '조치 안내' '미수집' 482 274

    Surface 18 370 764 43 $theme.tray
    TextLine '판정 기준 조회' 30 382 15 $theme.text -Bold
    TextLine '화면 이동 미연결' 613 383 13 $theme.muted
}

function DrawCriteria {
    Surface 18 91 764 46 $theme.tray
    TextLine '적용 기준 버전' 30 105 14 $theme.muted
    TextLine '미수집' 218 103 16 $theme.text -Bold
    TextLine '읽기 전용' 681 105 14 $theme.muted

    Readout 'OCV 하한' '— V' 18 149 248
    Readout 'OCV 상한' '— V' 276 149 248
    Readout 'IR 상한' '— mΩ' 534 149 248

    Panel '전기적 특성군 경계' 18 223 764 97
    Detail 'A/B 경계' '— V' 30 259
    Detail 'B/C 경계' '— V' 419 259

    Readout 'LOT 보류 기준' '— 건' 18 333 377
    Readout '재검 한도' '— 회' 405 333 377
}

$scale = [Math]::Min($Width/800.0, $Height/480.0)
foreach ($screen in $screens.GetEnumerator()) {
    $bitmap = [Drawing.Bitmap]::new($Width, $Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([Drawing.ColorTranslator]::FromHtml($theme.background))
        $graphics.TranslateTransform([single](($Width-800*$scale)/2),[single](($Height-480*$scale)/2))
        $graphics.ScaleTransform([single]$scale,[single]$scale)
        $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        TextLine 'CELLECT / 2A' 18 10 12 $theme.cyan -Bold
        TextLine $screen.Value 18 29 28 $theme.text -Bold
        DrawAlarmLamps
        Surface 579 12 203 26 $theme.tray
        TextLine 'PLC 미연동' 589 16 14 $theme.amber -Bold
        TextLine '회차 —    /    최근 관측 —' 579 48 13 $theme.muted
        Rectangle 18 75 764 1 $theme.border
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
        $active = switch ($screen.Key) { B210 { 'B200' }; B220 { 'B200' }; B510 { 'B500' }; default { $screen.Key } }
        $i = 0
        foreach ($entry in $menu.GetEnumerator()) {
            $x = 18 + $i*154
            $isBack = $screen.Key -eq 'B210' -and $entry.Key -eq 'B100'
            $isActive = $entry.Key -eq $active
            $fill = if ($isBack -or $isActive) { $theme.link } else { $theme.tray }
            $border = if ($isBack -or $isActive) { $theme.linkBorder } else { $theme.border }
            Surface $x 433 148 34 $fill $border
            if ($isActive) { Rectangle $x 433 148 2 $theme.cyan }
            $title = if ($isBack) { '← 메인 운전' } else { $entry.Value }
            $color = if ($isBack -or $isActive) { $theme.text } else { $theme.muted }
            TextLine $title ($x+12) 440 15 $color -Bold
            $i++
        }
        $bitmap.Save((Join-Path $PSScriptRoot ($screen.Key+'.png')), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}
