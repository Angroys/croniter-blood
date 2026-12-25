"""Peak memory of a fresh process: memory.py croniter|croniter_blood|none [walk|keep]"""
import resource, sys, zoneinfo
from datetime import datetime, timedelta
name, what = sys.argv[1], sys.argv[2]
if name != "none":
    m = __import__(name)
    D = datetime(2024, 5, 17, 9, 41, 30)
    if what == "walk":
        n = sum(1 for _ in m.croniter_range(D, D + timedelta(days=1826), "*/15 9-17 * * mon-fri"))
        it = m.croniter("0 9 * * mon-fri", D.replace(tzinfo=zoneinfo.ZoneInfo("America/New_York")))
        for _ in range(2000): it.get_next()
    elif what == "keep":
        kept = [m.croniter(f"{i % 60} {i % 24} * * mon-fri", D) for i in range(20000)]
        for c in kept: c.get_next()
print(f"{name:15} {what:5} {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6:.1f} MB")
