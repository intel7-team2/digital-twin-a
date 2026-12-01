"""Offline scan model: 3 s gap, sensor clearance and one active export.

Inputs are modeled at 100 ms. GX/Factory I/O remains the runtime check.
"""
import csv
import sys
with open(sys.argv[1], encoding='utf-16', newline='') as stream:
    rows = list(csv.reader(stream, delimiter='\t'))[3:]
instructions=[]
for row in rows:
    if row[2]: instructions.append((row[2], [row[3]] if row[3] else []))
    elif row[3]: instructions[-1][1].append(row[3])
start=instructions.index(('LD',['M2450']))
end=instructions.index(('RST',['M2433']),start)+1
program=instructions[start:end]
flags=[f'M24{n}3' for n in range(4)]
sensors=[f'X{0x1041+0x10*n:X}' for n in range(4)]
def simulate(clear_after):
    bits={s:True for s in sensors}
    elapsed,started,exports={},{},[]
    for scan in range(240):
        for n,flag in enumerate(flags):
            if flag in started and clear_after is not None and scan-started[flag]>=clear_after[n]:
                bits[sensors[n]]=False
        result=False
        for op,args in program:
            device=args[0]
            if op=='LD': result=bits.get(device,False)
            elif op=='ANI': result=result and not bits.get(device,False)
            elif op=='OUT' and device.startswith('T'):
                elapsed[device]=elapsed.get(device,0)+1 if result else 0
                bits[device]=elapsed[device]>=int(args[1][1:])
            elif op=='SET' and result:
                if device in flags and not bits.get(device):
                    exports.append((scan,device));started[device]=scan
                bits[device]=True
            elif op=='RST' and result:
                bits[device]=False
                if device.startswith('T'):elapsed[device]=0
            elif op not in ('SET','RST'):raise AssertionError((op,args))
            assert sum(bool(bits.get(m)) for m in flags)<=1,'Overlapping exports'
        if clear_after is None:assert bits.get('M2403'),'Stationary cell lost export hold'
    return exports
events=simulate([12,40,7,7])
assert [m for _,m in events]==flags,events
gaps=[(b[0]-a[0])/10 for a,b in zip(events,events[1:])]
assert min(gaps)>=3,'Shared gap collapsed in timer-expiry scan'
assert simulate(None)==[(0,'M2403')],'Stuck sensor duplicated handoffs'
print(f'exports={events}, min_gap_s={min(gaps):.1f}; stuck sensor: one export, no overlap/retrigger')
