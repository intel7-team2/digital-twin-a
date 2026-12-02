"""Configurable spare ports for the local Factory I/O bridge."""

import csv
from html import unescape
import io
import json
from pathlib import Path
import re


FOLDER = Path(__file__).resolve().parent
CONFIG = FOLDER / "pil2ya_packout_io_mapping.json"
SCENE = FOLDER.parent / "factoryio" / "scenes" / "pil2ya_packout.factoryio"
GROUPS = {
    "coil": ("Coil", "Factory I/O → PLC", "M", 1968, "BitInput"),
    "input": ("Input", "PLC → Factory I/O", "M", 2000, "BitOutput"),
    "holding": ("Holding Reg", "Factory I/O → PLC", "D", 123, "NumericInput"),
    "register": ("Input Reg", "PLC → Factory I/O", "D", 125, "NumericOutput"),
}
BRIDGE_RESERVED = {"M2721": "XYZ 실제 좌표 수신 완료", "M2781": "XYZ 목표 전송 허용"}


def team_area(device):
    number = int(device[1:])
    if device.startswith("M"):
        if 2500 <= number <= 2699:
            return "② 합류·분류"
        if 2700 <= number <= 2899:
            return "③ 포장·출고"
    elif device.startswith("D"):
        if 2030 <= number <= 2059 or 2500 <= number <= 2599:
            return "② 합류·분류"
        if 2060 <= number <= 2099 or 2600 <= number <= 2699:
            return "③ 포장·출고"
    return ""


def mapped_ports(defaults, assignments, scene_counts=None):
    if not isinstance(assignments, dict):
        raise ValueError("I/O 매핑 파일은 포트별 설정 객체여야 합니다.")
    used = {device for group in defaults.values() for device in group if device}
    used.update(BRIDGE_RESERVED)
    result = {group: list(devices) for group, devices in defaults.items()}
    for key, entry in assignments.items():
        group, separator, index_text = key.partition(":")
        if not separator or group not in GROUPS or not re.fullmatch(r"0|[1-9][0-9]*", index_text):
            raise ValueError(f"잘못된 포트 번호 · {key}")
        index = int(index_text)
        port, _, kind, limit, _ = GROUPS[group]
        if index >= limit or not isinstance(entry, dict):
            raise ValueError(f"잘못된 포트 설정 · {port} {index}")
        devices = result[group]
        if index < len(devices) and devices[index] is not None:
            raise ValueError(f"이미 연결된 포트 · {port} {index}")
        device = entry.get("device")
        if not isinstance(device, str) or not re.fullmatch(rf"{kind}[1-9][0-9]*", device) or not team_area(device):
            raise ValueError(f"{port} {index}에는 ②·③ 대역의 {kind} 주소를 입력하세요.")
        if device in used:
            raise ValueError(f"이미 사용 중인 주소 · {device}")
        used.add(device)
        if index >= len(devices):
            devices.extend([None] * (index + 1 - len(devices)))
        devices[index] = device
    for group, count in (scene_counts or {}).items():
        result[group].extend([None] * (count - len(result[group])))
    return {group: tuple(devices) for group, devices in result.items()}


def load_assignments(path=CONFIG):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_assignments(assignments, path=CONFIG):
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(assignments, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def scene_layout():
    try:
        scene = SCENE.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return {}, {}
    driver = re.search(r"<ModbusTCPClient\b.*?</ModbusTCPClient>", scene, re.S)
    # The scene stores its driver as a typed entry in some Factory I/O versions.
    if driver is None:
        driver = re.search(r'<PointIOCount[^>]*>\s*<PointIOOffset[^>]*>(?:(?!</)[\s\S])*?ReadCoils=', scene)
    if driver is None:
        return {}, {}
    names = {key: unescape(name) for name, key in re.findall(r'<\w+ Name="([^"]*)"[^>]*?\bKey="([^"]*)"', scene)}
    prefix = {value[-1]: group for group, value in GROUPS.items()}
    tags = {
        f"{prefix[port]}:{index}": names[key]
        for port, index, key in re.findall(r'<(BitInput|BitOutput|NumericInput|NumericOutput)(\d+) PointIOKey="([^"]+)"', driver[0])
        if key in names
    }
    counts = {}
    for group, (_, _, _, limit, port) in GROUPS.items():
        count = re.search(rf'\b{port}Count="(\d+)"', driver[0])
        if count:
            counts[group] = min(limit, int(count[1]))
    return tags, counts


def ladder_addresses():
    """Return explicit M/D operands and saved device comments for collision checks."""
    comments = {}
    for pattern in ("*글로벌코멘트.csv", "pil2ya_packout_comments.csv"):
        for path in FOLDER.glob(pattern):
            rows = csv.reader(io.StringIO(path.read_text(encoding="utf-16")), delimiter="\t")
            for row in rows:
                if len(row) == 2 and re.fullmatch(r"[MD][0-9]+", row[0]):
                    comments[row[0]] = row[1]
    latest = next((path for path in (FOLDER / "pil2ya_packout.csv",) if path.is_file()), None)
    if latest:
        rows = csv.reader(io.StringIO(latest.read_text(encoding="utf-16")), delimiter="\t")
        for row in rows:
            if len(row) >= 4 and re.fullmatch(r"[MD][0-9]+", row[3]):
                comments.setdefault(row[3], "래더 CSV에서 사용")
    return comments
