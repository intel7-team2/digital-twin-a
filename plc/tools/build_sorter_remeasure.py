"""Add the MC5 result mailbox to a GX Works2 Q03UDE SORTER export."""

import argparse
import csv
import re
from pathlib import Path


def operand_type(value):
    return re.match(r"[A-Z]+", value)[0]


def signature(row):
    instruction, args, _ = row
    return instruction, tuple(operand_type(arg) for arg in args)


def read_export(path):
    with path.open(encoding="utf-16", newline="") as stream:
        rows = list(csv.reader(stream, delimiter="\t"))
    instructions = []
    sizes = {}
    previous = None
    for step, line, op, arg, blank, pi, note in rows[3:]:
        if op:
            instructions.append((op, [arg] if arg else [], (line, blank, pi, note)))
            if previous is not None:
                sizes[signature(instructions[-2])] = int(step) - previous
            previous = int(step)
        else:
            instructions[-1][1].append(arg)
    return rows[:3], instructions, sizes


def patch_sorter(sorter, reference, output):
    header, instructions, sizes = read_export(sorter)
    _, _, reference_sizes = read_export(reference)
    sizes = reference_sizes | sizes | {("END", ()): 1}
    if any(arg in {"D2588", "D2589", "D2590", "D2591", "D2592", "D2596", "D2597", "D2598", "D2599"}
           for _, args, _ in instructions for arg in args):
        raise ValueError("SORTER already uses the MC5 result mailbox")

    trigger = next((i for i in range(len(instructions) - 1)
                    if instructions[i][:2] == ("SET", ["M2538"])
                    and instructions[i + 1][:2] == ("LD", ["M2538"])), None)
    if trigger is None:
        raise ValueError("expected the SORTER E1 pulse latch SET M2538")

    def rows(instructions):
        return [(op, args, ("", "", "", "")) for op, *args in instructions]

    # Independent counters mirror the original tester's simulated measurement ranges.
    clocks = [("LD", "SM402"), ("MOV", "K0", "D2588")]
    for device, limit in (("D2596", 31), ("D2597", 46), ("D2589", 60)):
        clocks += [("LD", "SM400"), ("INC", device), ("LD>=", device, f"K{limit}"),
                   ("MOV", "K0", device)]
    instructions[:0] = rows(clocks)
    trigger += len(clocks)

    # Publish once when the E1 pulse starts for a physical MC5 entry. M2507 is a manual
    # test emitter and has no original cell. The sequencer is the last write to the record.
    instructions[trigger + 1:trigger + 1] = rows([
        ("LDP", "M2538"), ("AND", "M2547"),
        ("+", "D2596", "K350", "D2590"), ("+", "D2597", "K15", "D2591"),
        ("MPS",), ("AND=", "D2589", "K0"), ("MOV", "K349", "D2590"),
        ("MRD",), ("AND=", "D2589", "K1"), ("MOV", "K381", "D2590"),
        ("MRD",), ("AND=", "D2589", "K2"), ("MOV", "K61", "D2591"),
        ("MRD",), ("*", "D2590", "D2591", "D2598"), ("MOV", "K1", "D2592"),
        ("MRD",), ("AND>=", "D2598", "K11000"), ("MOV", "K2", "D2592"),
        ("MRD",), ("AND>=", "D2598", "K16500"), ("MOV", "K3", "D2592"),
        ("MRD",), ("AND<", "D2590", "K350"), ("MOV", "K9", "D2592"),
        ("MRD",), ("AND>", "D2590", "K380"), ("MOV", "K9", "D2592"),
        ("MRD",), ("AND>", "D2591", "K60"), ("MOV", "K9", "D2592"),
        ("MPP",), ("INC", "D2588"),
        ("AND=", "D2588", "K0"), ("INC", "D2588"),
    ])

    step = 0
    body = []
    for op, args, (line, blank, pi, note) in instructions:
        body.append([step, line, op, args[0] if args else "", blank, pi, note])
        body.extend([["", "", "", arg, "", "", ""] for arg in args[1:]])
        step += sizes[signature((op, args, None))]
    with output.open("x", encoding="utf-16", newline="") as stream:
        csv.writer(stream, delimiter="\t", quoting=csv.QUOTE_ALL).writerows(header + body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sorter", type=Path)
    parser.add_argument("reference", type=Path, help="GX export with arithmetic instruction step sizes")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patch_sorter(args.sorter, args.reference, args.output)
