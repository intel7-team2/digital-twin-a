"""Patch role1 ladder CSV: merge export for testers 2-4 (docs/role1/역할1_IO표.txt §7 "다음 단계 1"),
and the shared 3 s gap flag as the doc specifies (M2450 -> T250 K30 -> RST M2450).

in : role1_main.csv (GX Works2 Edit > Write to CSV File)   out: role1_main_merge.csv (Read from CSV File)
"""
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
text = open(src, 'rb').read().decode('utf-16')
lines = text.split('\r\n')
head, body = lines[:3], [l for l in lines[3:] if l.strip()]


def cells(l):
    return [c.strip('"') for c in l.split('\t')]


# group rows into instructions: (instr, [operands])
instrs = []
for l in body:
    c = cells(l)
    if c[2]:
        instrs.append([c[0], c[2], [c[3]] if c[3] else []])
    else:
        instrs[-1][2].append(c[3])

# learn step sizes from the file: key = (instruction, operand kinds)
def kind(op):
    m = re.match(r'([A-Z]+)', op)
    return m.group(1) if m else op

# RST timer is four steps in the existing QCPU export plc/pil2ya_packout.csv (328 -> 332).
sizes = {('END', ()): 1, ('RST', ('T',)): 4}
for a, b in zip(instrs, instrs[1:]):
    if a[0] and b[0]:
        sizes[(a[1], tuple(kind(o) for o in a[2]))] = int(b[0]) - int(a[0])


def find(seq):
    """index of the first instruction run equal to seq [(instr, ops), ...]"""
    for i in range(len(instrs)):
        if all(i + k < len(instrs) and instrs[i + k][1] == ins and instrs[i + k][2] == ops
               for k, (ins, ops) in enumerate(seq)):
            return i
    raise SystemExit(f'not found: {seq[:3]}')


# 1) replace tester-1 export block (LD X1041 ... RST M2403) with the 4-tester version
start = find([('LD', ['X1041']), ('MPS', [])])
end = find([('LD', ['T211']), ('RST', ['M2403'])]) + 2
new = [('LD', ['M2450']), ('OUT', ['T250', 'K30']),          # shared gap: flag up 3 s, then down
       ('LD', ['T250']), ('RST', ['M2450']), ('RST', ['T250'])]
for n in range(4):
    x = f'X{0x1041 + 0x10 * n:X}'
    m = f'M24{n}3'
    t = f'T2{n + 1}1'
    new += [('LD', [x]), ('ANI', ['M2450'])]
    # Never overlap exports, including when an occupied exit takes longer than the gap.
    new += [('ANI', [f'M24{other}3']) for other in range(4)]
    new += [('SET', [m]),
            ('LD', [m]), ('OUT', [t, 'K7']), ('SET', ['M2450']),
            # Minimum 0.7 s hold; wait for sensor clearance to avoid counting a stationary cell twice.
            ('LD', [t]), ('ANI', [x]), ('RST', [m])]
instrs[start:end] = [['', ins, ops] for ins, ops in new]

# 2) exit belts 2-4: run while no cell at the end OR while exporting (like Y1019)
for n in (1, 2, 3):
    x = f'X{0x1041 + 0x10 * n:X}'
    y = f'Y{0x1019 + n:X}'
    i = find([('MRD', []), ('ANI', [x]), ('OUT', [y])])
    instrs[i:i + 3] = [['', 'MRD', []], ['', 'LDI', [x]], ['', 'OR', [f'M24{n}3']], ['', 'ANB', []],
                       ['', 'OUT', [y]]]

# renumber steps
step = 0
out = head[:]
for ins, ops in [(i[1], i[2]) for i in instrs]:
    key = (ins, tuple(kind(o) for o in ops))
    if key not in sizes:
        raise SystemExit(f'unknown step size for {key}')
    first = ops[0] if ops else ''
    out.append(f'"{step}"\t""\t"{ins}"\t"{first}"\t""\t""\t""')
    for o in ops[1:]:
        out.append(f'""\t""\t""\t"{o}"\t""\t""\t""')
    step += sizes[key]
open(dst, 'wb').write(('\r\n'.join(out) + '\r\n').encode('utf-16'))
print(f'{dst}: {len(instrs)} instructions, {step} steps')
