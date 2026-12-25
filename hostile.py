import random, sys, threading, resource, zoneinfo
from datetime import datetime
sys.path.insert(0, sys.argv[1])
from croniter_blood import croniter, _native
import ctypes
R=random.Random(5)
# raw bytes straight into every Blood entry point
kinds={}
for i in range(60000):
    n=R.choice([0,1,5,19,20,21,40,90]); rec=bytearray(R.randbytes(n))
    if n>=20 and R.random()<.8:
        rec[0]=R.choice([5,6,7]); rec[2:20]=bytes([R.choice([0,1,2]) if k%2==0 else 0 for k in range(18)])
    rec=bytes(rec)
    out=_native.Walls(); a=_native.walk(rec,n,R.randint(-2**63,2**63-1) if R.random()<.3 else R.randint(-10**15,10**16),R.randint(0,7),R.randint(-5,60),out,4)
    st=_native.State(*[R.randint(-2**62,2**62) if R.random()<.05 else R.randint(-3,3) for _ in range(40)])
    b=_native.zoned(rec,n,st,40)
    kinds[a]=kinds.get(a,0)+1
print("raw records", sorted(kinds.items()))
# threads
exp={}
es=["*/%d %d * * *"%(m,h) for m in range(1,30) for h in range(24)]
def w(out):
    for e in es:
        it=croniter(e, datetime(2024,1,1,tzinfo=zoneinfo.ZoneInfo("Europe/London"))); out.append([it.get_next() for _ in range(5)])
sys.setswitchinterval(1e-6)
outs=[[] for _ in range(8)]; ts=[threading.Thread(target=w,args=(o,)) for o in outs]
[t.start() for t in ts]; [t.join() for t in ts]
print("threads agree", all(o==outs[0] for o in outs))
m0=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
for i in range(200000):
    try: croniter(es[i%len(es)] if i%3 else "1,2,bad * * * *", 5).get_next()
    except ValueError: pass
print("leak bytes over 200k objects", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss-m0)
