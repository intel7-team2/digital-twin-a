"""Launch the team's integrated Factory I/O scene and bridge on this Windows PC."""
import argparse
import logging
import os
from pathlib import Path
import socket
import sys
import time

from bridge import settings
from bridge.app import Bridge

ROOT = Path(__file__).resolve().parent
SINGLE_CONFIG = ROOT / "bridge/config/line_2a_single_cpu.toml"
SPLIT_CONFIG = ROOT / "bridge/config/line_2a_packout3.toml"
SCENE = ROOT / "factoryio/scenes/line_2a_packout3.factoryio"
SINGLE_PROJECT = ROOT / "plc/team_single_cpu/Team_2A.gxw"
SPLIT_PROJECTS = (
    ("A · ① 투입·측정", ROOT / "plc/role1/pivot_arm_sorter.gxw"),
    ("B · ② 합류·분류·재측정", ROOT / "plc/role2/zone2_sorter.gxw"),
    ("C · ③ 포장·출고", ROOT / "plc/pil2ya_packout_3line/packout_3line_q03ude.gxw"),
)


def check_setup(config, projects, split):
    for path in (SCENE, *(path for _, path in projects)):
        if not path.is_file():
            raise FileNotFoundError(path)
    plc = config["plc"]
    if split:
        valid = plc["backend"] == "multi" and [route["mx"]["simulator"] for route in plc["route"]] == [1, 2, 3]
    else:
        valid = plc["backend"] == "mx" and plc["mx"]["simulator"] == 1
    if not valid or config["sim"]["enabled"]:
        raise ValueError("GX Simulator2 구성과 실행 모드가 일치하지 않습니다.")
    for section in ("fio", "hmi", "live"):
        config_section = config[section]
        address = (config_section["host"], config_section["port"])
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind(address)
            except OSError as error:
                raise OSError(f"{address[1]} 포트를 열 수 없습니다. 같은 포트의 기존 브리지를 확인하세요.") from error


def open_projects(projects, split):
    print("GX Simulator2를 A → B → C 순서로 시작하세요." if split else "Team_2A 프로젝트에서 GX Simulator2 A만 시작하세요.")
    for label, path in projects:
        while True:
            os.startfile(path)
            answer = input(f"{label} · RUN 확인 후 Enter / 다시 열기 R / 종료 Q: ").strip().lower()
            while answer not in ("", "r", "q"):
                answer = input("RUN이면 Enter, 다시 열기 R, 종료 Q: ").strip().lower()
            if answer == "q":
                return False
            if not answer:
                break
    return True


def restart_plcs(config):
    """STOP then RUN every simulator the profile uses. The packout robot steps and pallet counters are
    cleared only on the first scan (SM402), so a run stopped mid-cycle leaves a lane waiting for a cell
    the scene reload removed; the line RESET does not clear them."""
    from bridge.drivers.mx import MxDriver
    plc = config["plc"]
    routes = plc["route"] if plc["backend"] == "multi" else [{"mx": plc["mx"]}]
    for route in routes:
        mx = route["mx"]
        driver = MxDriver(target=mx.get("target", "simulator2"), cpu=mx.get("cpu", "Q03UDE"),
                          simulator=mx.get("simulator", 0), timeout_s=float(mx.get("timeout_s", 3.0)))
        try:
            driver.set_cpu_status(1)
            time.sleep(1.0)
            driver.set_cpu_status(0)
            time.sleep(1.0)
        finally:
            driver.close()
        print(f"GX Simulator2 {mx.get('simulator', 1)}: STOP → RUN (첫 스캔 초기화)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="실행 파일, 시뮬레이터 순서, 포트만 확인")
    mode.add_argument("--bridge-only", action="store_true", help="GX와 Factory I/O를 이미 열어 둔 경우")
    parser.add_argument("--split", action="store_true", help="기존 A/B/C 분리 시운전 프로필")
    parser.add_argument("--db", action="store_true", help="팀 API에 demo 회차를 기록")
    parser.add_argument("--fresh", action="store_true",
                        help="시작 전에 GX Simulator2를 STOP→RUN 해 래더 첫 스캔 초기화(로봇 단계·카운터)를 다시 실행")
    args = parser.parse_args()

    os.chdir(ROOT)
    config = settings.load(SPLIT_CONFIG if args.split else SINGLE_CONFIG)
    projects = SPLIT_PROJECTS if args.split else (("A · 2A 통합", SINGLE_PROJECT),)
    check_setup(config, projects, args.split)
    collector = config["collector"]
    collector["enabled"] = args.db
    if args.db and not all(os.environ.get(key) for key in ("BATTERY_API_URL", "BATTERY_API_KEY")):
        raise ValueError("DB 모드에는 BATTERY_API_URL과 BATTERY_API_KEY가 필요합니다.")
    if args.check:
        print("통합 씬·GX 프로젝트 확인. 포트 502/5010/8765 사용 가능.")
        return 0
    if not args.bridge_only and not open_projects(projects, args.split):
        return 0

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    state = ROOT / config.get("rework", {}).get("state_path", "") if config.get("rework", {}).get("state_path") else None
    if args.fresh:
        restart_plcs(config)
        if state and state.exists():
            # the PLC and scene start over, so MC5 identities from the last run no longer apply; a restored
            # state would block rework tracking and every measurement would be recorded without a cell ID
            state.unlink()
            print("재측정 추적 상태 초기화 (이전 run 기록 삭제)", flush=True)
    elif state and state.exists():
        print("주의: 이전 run의 재측정 추적 상태를 복원합니다. 라인 시작 전에 STOP → RESET → START를 한 번 하거나 "
              "--fresh로 다시 시작하세요. 그대로 시작하면 측정 기록에 셀 ID가 빠집니다.", flush=True)
    print("팀 DB demo 기록 켜짐." if args.db else "로컬 시험 모드. 팀 DB 기록 꺼짐.", flush=True)
    bridge = Bridge(config)
    bridge.start()
    try:
        if not args.bridge_only:
            os.startfile(SCENE)
        print("Factory I/O: Play → F4 → Connect → 초록 연결 확인 → 씬 START")
        print("연결 상태 http://127.0.0.1:8765/health · 종료는 씬 STOP 후 Ctrl+C", flush=True)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit(0)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
