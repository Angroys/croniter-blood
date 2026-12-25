"""Medians of 9 runs, original and Blood in turn in one process. Garbage collection is on, as in real use."""
import gc, statistics, sys, time, zoneinfo
from datetime import datetime, timedelta
import croniter as A
import croniter_blood as B

D = datetime(2024, 5, 17, 9, 41, 30)
NY = D.replace(tzinfo=zoneinfo.ZoneInfo("America/New_York"))
UTC = D.replace(tzinfo=zoneinfo.ZoneInfo("UTC"))
MIX = ["*/5 * * * *", "0 9 * * mon-fri", "30 2 1,15 * *", "0 0 * * 0", "15 10 l * *", "0 22 * * 1-5", "23 0-20/2 * * *",
       "0 0 1 1 *", "0 12 * * fri#2", "*/10 8-18 * 3-9 *"]


def first(m, start, prev=False):
    def f(n):
        for i in range(n):
            c = m.croniter(MIX[i % 10], start)
            (c.get_prev if prev else c.get_next)(datetime)
    return f


def steps(m, e, start, ret):
    def f(n):
        c = m.croniter(e, start)
        for _ in range(n): c.get_next(ret)
    return f


def year(m, start):
    def f(n):
        assert len(list(m.croniter_range(start, start + timedelta(days=n), "*/15 9-17 * * mon-fri"))) > n
    return f


def many(name):
    def make(m):
        g = getattr(m.croniter, name)
        extra = (D,) if name == "match" else ()
        def f(n):
            for i in range(n): g(MIX[i % 10], *extra)
        return f
    return make


def gap(m):  # every second of a skipped hour must be tried and refused
    z = datetime(2024, 3, 10, 1, 59, 59, tzinfo=zoneinfo.ZoneInfo("America/New_York"))
    def f(n):
        for _ in range(n): m.croniter("* * * * * *", z).get_next(datetime)
    return f


CASES = [
    ("one expression: create, next run (naive)", lambda m: first(m, D), 1, 300),
    ("one expression: create, previous run (naive)", lambda m: first(m, D, True), 1, 300),
    ("one expression: create, next run (New York)", lambda m: first(m, NY), 1, 300),
    ("5000 expressions: create, next run (naive)", lambda m: first(m, D), 5000, 1),
    ("10 runs in a row, */5 (naive, datetime)", lambda m: steps(m, "*/5 * * * *", D, datetime), 10, 100),
    ("20000 runs in a row, */5 (naive, datetime)", lambda m: steps(m, "*/5 * * * *", D, datetime), 20000, 1),
    ("20000 runs in a row, */5 (naive, float)", lambda m: steps(m, "*/5 * * * *", D, float), 20000, 1),
    ("5000 runs in a row, weekdays 9:00 (New York)", lambda m: steps(m, "0 9 * * mon-fri", NY, datetime), 5000, 1),
    ("croniter_range, 5 years of */15 9-17 mon-fri (naive)", lambda m: year(m, D), 1826, 1),
    ("croniter_range, 1 year of the same (New York)", lambda m: year(m, NY), 365, 1),
    ("5000 x is_valid", many("is_valid"), 5000, 1),
    ("5000 x expand", many("expand"), 5000, 1),
    ("5000 x match (naive)", many("match"), 5000, 1),
    ("worst case: every second of a skipped hour", gap, 1, 1),
]
part = [int(x) for x in sys.argv[1:3]] or [0, len(CASES)]
for name, make, n, loops in CASES[part[0]:part[1]]:
    fa, fb = make(A), make(B)
    fa(min(n, 10)); fb(min(n, 10))
    ta, tb = [], []
    for run in range(9):
        for f, t in ((fa, ta), (fb, tb)) if run % 2 else ((fb, tb), (fa, ta)):
            gc.collect()
            s = time.perf_counter()
            for _ in range(loops): f(n)
            t.append((time.perf_counter() - s) * 1000 / loops)
    a, b = statistics.median(ta), statistics.median(tb)
    print(f"{name:55} {a:10.4f} {b:10.4f} ms {a / b:6.1f}x", flush=True)
