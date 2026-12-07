"""Build an editable Grafana Canvas model of the 2A equipment layout."""


STEP_PLUGIN = "cellect-stepper-panel"
STEP_FIELDS = ("현재 단계", "전체 단계")


def plant_floor():
    layers, markers = [], {}
    navy, steel, edge = "#173746", "#819CA9", "#BACDD6"
    teal, amber, rework = "#276D65", "#9B6216", "#C39343"
    trace = "#CF3C12"

    def layer(kind, x, y, w, h, text="", *, field=None, fill=None, border=None,
              radius=4, size=14, color=navy, align="center", rotation=0):
        label = {"fixed": text}
        if field:
            label.update(mode="field", field=field)
        item = {
            "name": f"{field or text or kind}-{len(layers)}", "type": kind,
            "constraint": {"horizontal": "scale", "vertical": "scale"},
            "placement": {
                "left": round(x / 16, 3), "right": round((1600 - x - w) / 16, 3),
                "top": round(y / 8, 3), "bottom": round((800 - y - h) / 8, 3), "rotation": rotation,
            },
            "config": {"text": label, "color": {"fixed": color}, "align": align, "valign": "middle", "size": size},
        }
        if fill:
            item["background"] = {"color": {"fixed": fill}}
        if border:
            item["border"] = {"width": 1, "radius": radius, "color": {"fixed": border}}
        layers.append(item)

    def box(x, y, w, h, fill, border=None, radius=4, rotation=0):
        layer("rectangle", x, y, w, h, fill=fill, border=border, radius=radius, rotation=rotation)

    def tag(text, x, y, w, h=25, *, size=14, fill=None, color=navy, align="center"):
        layer("rectangle" if fill else "text", x, y, w, h, text, fill=fill, size=size, color=color, align=align)

    def conveyor(x, y, length, vertical=False):
        w, h = (23, length) if vertical else (length, 23)
        box(x + 4, y + 4, w, h, "#8099A6")
        box(x, y, w, h, "#A6BDC8", steel)
        for n in range(6, length - 7, 22):
            if vertical:
                box(x + 4, y + n, 15, 10, "#D6E4E9")
            else:
                box(x + n, y + 4, 10, 15, "#D6E4E9")

    def enclosure(x, y, w, h, fill="#EDF4F7"):
        box(x + 5, y + 6, w, h, "#B7C9D1")
        box(x, y, w, h, "#BDCED7", steel, 7)
        box(x + 5, y + 5, w - 10, h - 10, fill, steel, 5)
        for px in (x + 8, x + w - 20):
            for py in (y + 8, y + h - 20):
                box(px, py, 12, 12, "#819BA8")

    def arrow(x, y, symbol="▶", color=teal):
        tag(symbol, x, y, 27, 24, size=14, color=color)

    def mark(code, x, y, width):
        # Anchor every history marker at the upper midpoint of its equipment or slot.
        markers[code] = (x + width / 2, y)

    for x, w, number, title, detail, tint in (
        (22, 525, "01", "셀 투입 · 병렬 전기검사", "ID·외관 비전 / T1–T4 OCV·IR", "#F3F7FA"),
        (560, 347, "02", "ID 재확인 · 분류", "비전 ID 정합 / A·B·C 분기", "#F3F7FA"),
        (920, 657, "03", "3라인 포장 · 팩 라인 인계", "픽앤플레이스 / 동일 특성군 4셀", "#EFF6F4"),
    ):
        box(x + 3, 31, w, 575, "#DAE5EB")
        box(x, 26, w, 575, tint, edge, 9)
        tag(number, x + 15, 45, 39, 29, size=13, fill=navy, color="#FFFFFF")
        tag(title, x + 67, 41, w - 81, 35, size=19, align="left")
        tag(detail, x + 16, 78, w - 30, 27, size=13, color="#526B78", align="left")

    # Feed and four fenced measurement cells.
    conveyor(41, 348, 159)
    conveyor(177, 154, 406, True)
    conveyor(510, 154, 406, True)
    tag("IN", 33, 296, 49, size=14)
    mark("2A-IN", 41, 348, 32)
    arrow(43, 348)
    for x, name, code in ((77, "ID 비전", "2A-VIS1"), (128, "외관", "2A-VIS2")):
        box(x, 329, 44, 45, "#E4EDF1", steel)
        box(x + 10, 334, 22, 13, "#557E8D")
        tag(name, x - 5, 284, 54, size=12)
        mark(code, x, 329, 44)
    for number, y in enumerate((151, 278, 405, 532), 1):
        conveyor(190, y + 4, 334)
        enclosure(250, y - 31, 190, 84)
        box(276, y - 18, 82, 55, "#FBFDFE", steel, 6)
        box(284, y + 11, 65, 17, "#D5E5EC", edge)
        box(374, y + 4, 43, 29, "#87A9B3", "#557B89", 10)
        box(382, y - 12, 35, 13, "#456E7D", steel, rotation=-36)
        box(400, y - 18, 17, 17, "#557F8C", steel, 9)
        tag(f"T{number}", 280, y - 15, 74, 27, size=17)
        arrow(461, y + 4)
        mark(f"2A-T{number}", 250, y - 31, 190)

    # The transfer mainline passes the ID verification portal and sorter.
    conveyor(524, 348, 430)
    arrow(528, 348)
    enclosure(613, 318, 112, 79)
    box(633, 329, 72, 15, "#658D9C", steel)
    box(663, 344, 15, 18, "#30576A")
    tag("IDC", 622, 266, 94, 30, size=17)
    mark("2A-IDC", 613, 318, 112)
    enclosure(771, 316, 119, 82, "#E7F2F0")
    for offset in (18, 48, 78):
        box(771 + offset, 335, 16, 38, "#ABC9C7", steel, rotation=22)
    tag("SORT", 779, 264, 103, 30, size=17)
    mark("2A-SORT", 771, 316, 119)
    arrow(896, 348)

    # Recheck bypass and reject spurs sit below the main equipment zones.
    box(27, 616, 1546, 126, "#E7EFF2", edge, 8)
    for x in (574, 826):
        for y in range(374, 666, 23):
            box(x, y, 12, 12, rework)
    for x in range(582, 830, 23):
        box(x, 665, 13, 12, rework)
    arrow(816, 575, "▼", amber)
    arrow(594, 659, "◀", amber)
    arrow(566, 394, "▲", amber)
    enclosure(647, 636, 118, 67, "#FCF1D9")
    tag("RT · 재검", 652, 656, 107, 29, size=15, color=amber)
    tag("PASS → 본선 복귀", 372, 640, 181, size=13, color=amber, align="right")
    mark("2A-RT", 647, 636, 118)
    for y in range(379, 657, 24):
        box(143, y, 10, 12, "#B79B9F")
    for x in range(766, 863, 24):
        box(x, 707, 12, 10, "#B79B9F")
    for x, y, code in ((111, 650, "2A-RJ1"), (858, 693, "2A-RJ2")):
        box(x, y, 113, 29, "#F1E1E1", "#BE969A")
        tag(f"{code[-3:]} · NG 배출", x + 2, y + 2, 111, size=12, color="#843C45")
        mark(code, x, y, 113)

    # Three packing gantries, sample four-position kits, and common outfeed.
    conveyor(946, 171, 385, True)
    conveyor(1456, 171, 385, True)
    for index, y in enumerate((168, 348, 530), 1):
        group = "ABC"[index - 1]
        conveyor(957, y, 509)
        tag(group, 983, y - 36, 48, 28, size=17, fill="#D1E7E2", color=teal)
        mark(f"그룹 {group}", 983, y - 36, 48)
        enclosure(1064, y - 30, 169, 81, "#EBF5F3")
        box(1077, y - 19, 141, 17, "#71979E", "#5B7F89", 4)
        box(1083, y - 2, 16, 35, "#A4BEC3", steel)
        box(1197, y - 2, 16, 35, "#A4BEC3", steel)
        box(1138, y - 7, 15, 29, "#4A7780", steel)
        box(1128, y + 19, 35, 12, "#4A7780", steel)
        tag(f"P{index} · 포장", 1068, y + 49, 161, 25, size=13)
        box(1252, y - 11, 158, 53, "#77949F", steel, 7)
        box(1255, y - 15, 150, 50, "#D7E5E9", steel, 7)
        for slot in range(4):
            x = 1265 + 33 * slot
            box(x, y - 7, 24, 32, "#FAFDFC", steel, 5)
            tag(str(slot + 1), x + 1, y - 5, 22, 26, size=12, color="#56717D")
            mark(f"{group} slot {slot + 1}", x, y - 7, 24)
        arrow(1419, y)
    conveyor(1472, 348, 88)
    arrow(1510, 348)
    tag("OUT", 1486, 295, 66, 27, size=17)
    tag("팩 라인 인계", 1479, 381, 85, 23, size=11)
    mark("2A-OUT", 1472, 348, 88)

    tag("▶  본선 이송    ·    점선  재검 및 NG 분기", 46, 709, 509, 24, size=13, color="#526B78", align="left")
    tag("●  선택 이력 지점", 1243, 709, 294, 24, size=13, color=trace, align="right")
    for code, (center, top) in markers.items():
        for color, size in (("#FFFFFF", 40), (trace, 26)):
            layer("text", center - 25, top - 32, 50, 48, "\u200b", field=f"이력 {code}", color=color, size=size)
    layer("text", 24, 752, 1552, 39, "\u200b", field="상세", size=16)

    return {
        "id": 70, "type": "canvas", "title": "2A 통합 설비 배치 · 셀 이송 흐름",
        "description": "2A 공정의 개략 배치입니다. 지도 표시는 선택한 셀 이력을 사용합니다.",
        "links": [
            {"title": "화면에 맞춰 확대",
             "url": "/d/cellect-2a-line-layout?kiosk&"
                    "${run_id:queryparam}&${cell_id:queryparam}&${trace_step:queryparam}&from=${__from}&to=${__to}"},
            {"title": "공정 관제에서 단계 기록 보기",
             "url": "/d/cellect-2a-process?${run_id:queryparam}&${cell_id:queryparam}&${trace_step:queryparam}"
                    "&from=${__from}&to=${__to}"},
        ],
        "options": {"inlineEditing": False, "root": {
            "name": "2A 설비 공정도", "type": "frame", "elements": layers,
            "background": {"color": {"fixed": "#EDF4F7"}},
        }},
    }
