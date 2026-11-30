"""What the PLC is asked to do for alarms (docs/hmi/alarm-contract.md), done inside the simulated PLC.

The real PLC will do this in ladder. Here it lets the bridge, HMI and SCADA be built and tested against
the agreed words before the PLC team has them:

    D2910~D2917  alarm active bits      code = word * 16 + bit + 1
    D2918~D2925  unacknowledged bits
    D2926        first-out code (first line-stopping alarm since the last reset)
    D2927        summary: b0 emergency, b1 high, b2 medium, b3 low, b8 any unacknowledged
    M2204 / M2205  1 Hz / 2 Hz flash
    M2210~M2214  tower lamp red, yellow, green, blue, buzzer
    in: M2263 ACK, M2264 buzzer silence, M2262 RESET (pulses from the bridge)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

ACTIVE_BASE, UNACK_BASE, WORDS = 2910, 2918, 8
FIRST_OUT, SUMMARY = 2926, 2927
FLASH, FAST_FLASH = 2204, 2205
LAMPS = {"red": 2210, "yellow": 2211, "green": 2212, "blue": 2213, "buzzer": 2214}
ACK, SILENCE, RESET = "M2263", "M2264", "M2262"


@dataclass
class Rule:
    code: int
    priority: int            # 0 emergency, 1 high, 2 medium, 3 low
    latch: bool              # stays active after the cause is gone, until RESET
    cause: Callable[[dict], bool]
    stops_line: bool = False


class AlarmLogic:
    def __init__(self, rules: list[Rule]):
        self.rules = {r.code: r for r in rules}
        self.active: set[int] = set()
        self.unack: set[int] = set()
        self.first_out = 0
        self.silenced = False
        self.buzz_once_until = 0.0
        self.prev_in = {ACK: 0, SILENCE: 0, RESET: 0}
        self.out: dict[str, int] = {}

    def step(self, signals: dict, inputs: dict, now: float, running: bool) -> None:
        edge = {k: inputs.get(k, 0) and not self.prev_in[k] for k in self.prev_in}
        self.prev_in = {k: inputs.get(k, 0) for k in self.prev_in}
        if edge[ACK]:
            self.unack.clear()
        if edge[SILENCE]:
            self.silenced = True
        if edge[RESET]:
            self.active = {c for c in self.active if self.rules[c].cause(signals)}
            self.first_out = 0
        for code, rule in self.rules.items():
            on = bool(rule.cause(signals))
            if on and code not in self.active:
                self.active.add(code)
                self.unack.add(code)
                self.silenced = False
                if rule.priority == 2:
                    self.buzz_once_until = now + 0.5
                if rule.stops_line and not self.first_out:
                    self.first_out = code
            elif not on and code in self.active and not rule.latch:
                self.active.discard(code)
        self._outputs(now, running)

    def _outputs(self, now: float, running: bool) -> None:
        flash = int(now * 2) % 2 == 0       # 1 Hz: 0.5 s on / 0.5 s off
        fast = int(now * 4) % 2 == 0        # 2 Hz
        pri = {p: {c for c in self.active if self.rules[c].priority == p} for p in range(4)}
        unack = lambda p: bool(pri[p] & self.unack)  # noqa: E731
        red = yellow = buzzer = False
        if pri[0]:
            red, buzzer = fast, True
        elif pri[1]:
            red = flash if unack(1) else True
            buzzer = unack(1) and flash
        if pri[2]:
            yellow = flash if unack(2) else True
            buzzer = buzzer or now < self.buzz_once_until
        green = running and not pri[0] and not pri[1]
        if self.silenced:
            buzzer = False
        o = {f"M{FLASH}": int(flash), f"M{FAST_FLASH}": int(fast),
             f"M{LAMPS['red']}": int(red), f"M{LAMPS['yellow']}": int(yellow), f"M{LAMPS['green']}": int(green),
             f"M{LAMPS['blue']}": 0, f"M{LAMPS['buzzer']}": int(buzzer),
             f"D{FIRST_OUT}": self.first_out,
             f"D{SUMMARY}": sum(1 << p for p in range(4) if pri[p]) | (256 if self.unack & self.active else 0)}
        for w in range(WORDS):
            o[f"D{ACTIVE_BASE + w}"] = sum(1 << b for b in range(16) if (w * 16 + b + 1) in self.active)
            o[f"D{UNACK_BASE + w}"] = sum(1 << b for b in range(16) if (w * 16 + b + 1) in self.unack & self.active)
        self.out = o


def line_v0_rules() -> list[Rule]:
    """alarms.csv codes that line_v0 can actually produce. `s` = ladder memory + bridge-link state."""
    def lane_full(stock: str, moving: str):
        return lambda s: s.get(stock, 0) >= 4 and not s.get(moving, 0) and s.get("M2330", 0)

    return [
        Rule(1, 0, True, lambda s: s.get("M2018", 1) == 0, stops_line=True),           # E-stop (NC open)
        Rule(2, 1, True, lambda s: s.get("bridge_link_lost", 0), stops_line=True),     # M2252 not toggling
        Rule(3, 1, True, lambda s: s.get("M2390", 0) and s.get("fault_cause") == 3, stops_line=True),
        Rule(6, 2, False, lane_full("D2451", "M2341")),                                # waiting behind a set
        Rule(7, 2, False, lane_full("D2452", "M2342")),
        Rule(8, 2, False, lane_full("D2453", "M2343")),
        Rule(9, 1, True, lambda s: any(s.get(f"M{2500 + i}", 0) for i in range(10))),  # LOT hold
        Rule(17, 1, True, lambda s: s.get("M2390", 0) and s.get("fault_cause") == 17, stops_line=True),
    ]
