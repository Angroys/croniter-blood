"""Compares croniter_blood with the installed croniter on generated input. Usage: compare.py [seed] [scale]"""
import collections, copy, pickle, random, sys, zoneinfo
from datetime import date, datetime, timedelta, timezone, tzinfo
import dateutil.tz, pytz
import croniter as A
import croniter_blood as B

seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
scale = float(sys.argv[2]) if len(sys.argv) > 2 else 1
R = random.Random(seed)
cases, bad, raised = collections.Counter(), collections.Counter(), collections.Counter()


def show(v):
    if isinstance(v, datetime):
        return ("dt", v.isoformat(), v.fold, repr(v.tzinfo))
    if isinstance(v, (list, tuple)):
        return [show(x) for x in v]
    return (type(v).__name__, repr(v))


def run(f, m):
    random.seed(99)
    try:
        r = show(f(m))
    except Exception as e:
        text = str(e)
        if text.startswith("Traceback"):
            text = text.strip().splitlines()[-1]
        r = (type(e).__name__, [c.__name__ for c in type(e).__mro__], text.replace("croniter_blood", "croniter"))
    return r, random.random()


def check(group, f, note):
    cases[group] += 1
    a, b = run(f, A), run(f, B)
    raised[group] += isinstance(a[0], tuple) and len(a[0]) == 3
    if a != b:
        bad[group] += 1
        if bad[group] <= 4:
            print("DIFF", group, repr(note)[:300], "\n  orig ", str(a)[:400], "\n  blood", str(b)[:400])


LOW, HIGH = (0, 0, 1, 1, 0, 0, 1970), (59, 23, 31, 12, 7, 59, 2099)
MON, DOW = "jan feb mar apr may jun jul aug sep oct nov dec".split(), "sun mon tue wed thu fri sat".split()


def num(f, wild):
    if R.random() < wild:
        return R.choice(["0", "7", "00", "007", "60", "99", "100", "-1", "", "x", "l", "9" * 20, "1970", "2100", "٣", "1.5", "+1"])
    if f == 3 and R.random() < .3: return R.choice(MON)
    if f == 4 and R.random() < .4: return R.choice(DOW)
    return str(R.randint(LOW[f], HIGH[f]))


def item(f, w):
    k = R.random()
    if k < .3: return num(f, w)
    if k < .45: return f"{num(f, w)}-{num(f, w)}"
    if k < .55: return f"{num(f, w)}-{num(f, w)}/{num(0, w)}"
    if k < .7: return f"*/{R.randint(1, 30) if R.random() > w else num(f, w)}"
    if k < .78: return f"{num(f, w)}/{R.randint(1, 20)}"
    if k < .84: return "*"
    if f == 4: return R.choice([f"{num(f, w)}#{R.randint(1, 5)}", f"l{R.randint(0, 7)}", f"{num(f, w)}-{num(f, w)}#{R.randint(0, 6)}"])
    if f == 2: return R.choice(["l", f"{R.randint(1, 31)}w", f"w{R.randint(0, 33)}", f"{num(f, w)}-l", "?"])
    return num(f, w)


def field(f, w, star=.35):
    if R.random() < star: return "*"
    if R.random() < .06: return R.choice(["h", "r", f"h/{R.randint(0, 40)}", f"h({R.randint(0, 9)}-{R.randint(5, 40)})",
                                         f"r({R.randint(1, 9)}-{R.randint(5, 40)})/{R.randint(1, 9)}", "?"])
    return ",".join(item(f, w) for _ in range(R.choice([1, 1, 1, 2, 3])))


def expr(w=.02, n=None):
    n = n or R.choice([5, 5, 5, 6, 7])
    e = [field(f, w, .8 if f == 6 else .35) for f in range(n)]
    if R.random() < w: e = e[:R.randint(0, 7)] + ["*"] * R.randint(0, 2)
    s = R.choice([" ", " ", " ", "\t", "  "]).join(e)
    return s.upper() if R.random() < .15 else s


JUNK = "0123456789*/-,#?lwhrLWHR()@ \t\n\x0b\x1c\x00\u00a0\u3000éİK\ud800janmonsun"


def junk():
    if R.random() < .5:
        s = list(expr())
        for _ in range(R.randint(1, 4)):
            i = R.randrange(len(s) + 1)
            if R.random() < .5: s.insert(i, R.choice(JUNK))
            elif i < len(s): s[i] = R.choice(JUNK)
        return "".join(s)
    return "".join(R.choice(JUNK) for _ in range(R.randint(0, 30)))


def parse_cases(make, n, group):
    for _ in range(int(n * scale)):
        e = make()
        hid = R.choice([None, None, b"", b"abc", "héllo", R.randbytes(5)])
        sb, st = R.random() < .3, R.random() < .4
        sy = R.choice([None, None, 2023, 2024, [2021, 2022], [2023, 2024]])
        do = R.random() < .7
        ft = R.choice([None, None, R.uniform(0, 4e9)])
        ftz = R.choice([None, zoneinfo.ZoneInfo("Asia/Tokyo")])
        check(group, lambda m: m.croniter.expand(e, hid, sb, ft, ftz, st, sy, do), (e, hid, sb, ft, ftz, st, sy, do))
        check(group, lambda m: m.croniter.is_valid(e, hid, second_at_beginning=sb, strict=st, strict_year=sy, day_or=do), e)
        check(group, lambda m: [getattr(m.croniter(e, 0, hash_id=hid, second_at_beginning=sb), k) for k in
                                ("expanded", "nth_weekday_of_month", "expressions", "nearest_weekday", "fields")], e)


def walk(m, e, start, n, **kw):
    it = m.croniter(e, start, **kw)
    out = []
    for i in range(n):
        out.append(it.get_next(datetime) if not kw.get("is_prev") else it.get_prev(datetime))
        out.append(it.cur)
    out.append(it.get_prev(float) if not kw.get("is_prev") else it.get_next(float))
    out.append(it.get_current(datetime))
    return out


class Odd(tzinfo):
    """An hour forward from April to October, never folding."""
    def utcoffset(self, d): return timedelta(hours=2 if 4 <= d.month <= 9 else 1, seconds=30)
    def dst(self, d): return timedelta(hours=1 if 4 <= d.month <= 9 else 0)
    def tzname(self, d): return "ODD"


NAMES = ["America/New_York", "Europe/London", "Europe/Dublin", "Australia/Lord_Howe", "Pacific/Chatham", "Antarctica/Troll",
         "America/Sao_Paulo", "Asia/Tehran", "Africa/Casablanca", "Pacific/Apia", "America/St_Johns", "Asia/Tokyo"]


def some_expr(n=None):
    while True:
        e = expr(0, n)
        if A.croniter.is_valid(e, hash_id=b"q"): return e


def times(n, group, zone):
    for _ in range(int(n * scale)):
        e = some_expr()
        kw = dict(day_or=R.random() < .8, is_prev=R.random() < .5, implement_cron_bug=R.random() < .3, hash_id=b"q")
        if R.random() < .2: kw["expand_from_start_time"] = True
        if R.random() < .4: kw["max_years_between_matches"] = R.choice([1, 2, 5, 9])
        d = datetime(R.randint(1971, 2098), R.randint(1, 12), R.randint(1, 28), R.randint(0, 23), R.randint(0, 59), R.randint(0, 59), R.choice([0, 0, 500000, 999999, 1]))
        if zone:
            name = R.choice(NAMES)
            z = zoneinfo.ZoneInfo(name)
            if R.random() < .75:  # close to a change of offset
                d = d.replace(year=R.randint(1975, 2030))
                last = d
                for _ in range(400):
                    nxt = last + timedelta(days=1)
                    if last.replace(tzinfo=z).utcoffset() != nxt.replace(tzinfo=z).utcoffset(): break
                    last = nxt
                d = last + timedelta(minutes=R.randint(-600, 2400), seconds=R.randint(0, 59))
            k = R.random()
            if k < .5: d = d.replace(tzinfo=z, fold=R.randint(0, 1))
            elif k < .7: d = pytz.timezone(name).localize(d, is_dst=R.random() < .5)
            elif k < .85: d = d.replace(tzinfo=dateutil.tz.gettz(name), fold=R.randint(0, 1))
            elif k < .9: d = d.replace(tzinfo=Odd())
            else: d = d.replace(tzinfo=timezone(timedelta(minutes=R.randint(-800, 800))))
        elif R.random() < .3:
            d = R.choice([d.timestamp(), R.uniform(-6e10, 2.5e11), R.randint(-10**9, 10**10), R.uniform(0, 4e9)])
        k = R.randint(1, 12)
        check(group, lambda m: walk(m, e, d, k, **kw), (e, d, kw))


def ranges(n):
    for _ in range(int(n * scale)):
        e = some_expr(5) if R.random() < .7 else some_expr()
        a = datetime(R.randint(1999, 2030), R.randint(1, 12), R.randint(1, 28), R.randint(0, 23), R.randint(0, 3) * 15)
        b = a + timedelta(hours=R.randint(-400, 400))
        if R.random() < .5:
            z = R.choice([zoneinfo.ZoneInfo(R.choice(NAMES)), timezone.utc])
            a, b = a.replace(tzinfo=z), b.replace(tzinfo=z)
        elif R.random() < .3: a, b = a.timestamp(), b.timestamp()
        elif R.random() < .3: a, b = a.date(), b.date()
        elif R.random() < .1: b = b.timestamp()
        kw = dict(ret_type=R.choice([None, float, datetime, int]), exclude_ends=R.random() < .4, day_or=R.random() < .8,
                  expand_from_start_time=R.random() < .2, hash_id=b"q")
        import itertools
        check("range", lambda m: list(itertools.islice(m.croniter_range(a, b, e, **kw), 60)), (a, b, e, kw))
        check("match", lambda m: [m.croniter.match(e, a, hash_id="q"), m.croniter.match_range(e, a, b, hash_id="q"),
                                  m.croniter.match(e, a, precision_in_seconds=7200, hash_id="q")], (e, a, b))


def odd_calls():
    big = "9" * 5000
    exprs = ["", " ", "\0", "* * * *", "* * * * * * * *", "@daily", "@Daily ", "@hourly", "@nope", None, 5, b"* * * * *", "*" * 100000,
             "1," * 50000 + "1 * * * *", "* " * 100000, f"{big} * * * *", f"*/{big} * * * *", f"1-{big} * * * *", f"{big}-5 * * * *",
             f"* * {big}w * *", f"* * * * 1#{big}", f"* * * * l{big}", f"* * * * {big}#1", f"h({big}-5) * * * *", f"h(1-{big}) * * * *",
             f"h/{big} * * * *", f"h(1-5)/{big} * * * *", "0" * 4299 + "5 * * * *", "0" * 4300 + "5 * * * *", "h(1-" + "9" * 30 + ") * * * *",
             "h(" + "9" * 30 + "-" + "9" * 31 + ") * * * *", "0 0 31 2 *", "0 0 29 2 *", "0 0 30 2 *", "* * * * 5,5#3", "* * * * 5,6#3,l2",
             "0 0 l * 5", "0 0 l,3 2 *", "0 0 31-l * *", "0 0 15-l/4 * *", "\u00a0 * * * *", "* * * * *\n", "* * * * *\x1c", "\U0001f600 * * * *"]
    for e in exprs:
        for hid in (None, b"x", 5):
            check("odd", lambda m: m.croniter.expand(e, hash_id=hid), str(e)[:60])
            check("odd", lambda m: m.croniter.is_valid(e, hash_id=hid, strict=True), str(e)[:60])
            check("odd", lambda m: walk(m, e, datetime(2024, 1, 30), 3, hash_id=hid), str(e)[:60])
    for t in (None and 0, "x", float("nan"), float("inf"), -float("inf"), 1e300, 10**400, 1e12, -1e12, True, date(2020, 1, 1), object, 0.1, 1.5, 2**53,
              datetime.min, datetime.max, datetime.min.replace(tzinfo=timezone.utc), datetime.max.replace(tzinfo=timezone.utc),
              datetime.max.replace(tzinfo=timezone(timedelta(hours=-5))), datetime.min.replace(tzinfo=zoneinfo.ZoneInfo("Asia/Tokyo")),
              datetime.max.replace(tzinfo=zoneinfo.ZoneInfo("America/New_York")), datetime(9999, 12, 30, tzinfo=zoneinfo.ZoneInfo("America/New_York")),
              datetime(1, 1, 2, tzinfo=zoneinfo.ZoneInfo("Asia/Tokyo")), datetime(9999, 12, 31, 20, tzinfo=timezone(timedelta(hours=-5)))):
        for e in ("* * * * *", "0 0 1 1 *", "0 0 1 * 1", "* * * * * *", "0 0 1 1 * 0 1999"):
            for prev in (False, True):
                if t is None: continue
                check("odd", lambda m: walk(m, e, t, 3, is_prev=prev), (e, t, prev))
                check("odd", lambda m: m.croniter.match(e, t), (e, t))
    for y in (0, -1, True, 1.5, "3", 10**30, 1, 9999):
        check("odd", lambda m: walk(m, "0 0 30 2 *", 0, 2, max_years_between_matches=y), y)
        check("odd", lambda m: list(m.croniter("0 0 1 1 * 0 1999", 0, max_years_between_matches=y).all_next()), y)
    c = lambda m, *a, **k: m.croniter(*a, **k)
    d0 = datetime(2024, 5, 5, 5, 5)
    api = [
        lambda m: c(m, "* * * * *", d0).get_next(int), lambda m: c(m, "* * * * *", d0).get_next("x"), lambda m: c(m, "* * * * *", d0, int).get_next(),
        lambda m: c(m, "* * * * *", d0).get_current(int), lambda m: next(c(m, "* * * * *", d0)), lambda m: next(c(m, "* * * * *", d0, is_prev=True)),
        lambda m: [x for x, _ in zip(c(m, "5 4 * * *", d0, datetime), range(5))], lambda m: [x for x, _ in zip(c(m, "5 4 * * *", d0, is_prev=True).iter(datetime), range(5))],
        lambda m: [x for x, _ in zip(c(m, "5 4 * * *", d0).all_prev(datetime, start_time=99), range(5))],
        lambda m: (lambda i: [i.get_next(datetime, update_current=False), i.get_next(datetime, update_current=False), i.get_next(), i.get_next(update_current=False), i.get_next(), i.get_prev(), i.get_next(start_time=5), i.get_next(), i.cur])(c(m, "5 4 * * *", d0)),
        lambda m: (lambda i: [i.get_next(), i.get_next(), i.get_next(), i.set_current(100), i.get_next(), i.get_next(), i.set_current(None), i.set_current(7, force=False)])(c(m, "5 4 * * *", d0)),
        lambda m: c(m, "* * * * *", d0, expand_from_start_time=True).get_next(start_time=5),
        lambda m: (lambda i: [i.timestamp_to_datetime(5.5), i.timestamp_to_datetime(5, None), i._timestamp_to_datetime(5, timezone.utc), i.datetime_to_timestamp(d0)])(c(m, "* * * * *", d0.replace(tzinfo=pytz.utc))),
        lambda m: (lambda i, j: [i.get_next(), i.get_next(), j(i)])(c(m, "5 4 * * *", d0), lambda i: [x.get_next() for x in (copy.copy(i), copy.deepcopy(i), pickle.loads(pickle.dumps(i)), i)]),
        lambda m: (lambda i: [i.expanded.__setitem__(0, [7, 9]), i.get_next(datetime), i.expanded.__setitem__(4, [1]), i.get_next(datetime), setattr(i, "expanded", [[1], [2], ["l"], ["*"], ["*"]]), i.get_next(datetime)])(c(m, "5 4 * * *", d0)),
        lambda m: (lambda i: [i.nth_weekday_of_month.update({"*": {2}}), i.get_next(datetime), i.nearest_weekday.add(4), i.get_next(datetime)])(c(m, "5 4 * * *", d0)),
        lambda m: [m.croniter.value_alias(v, f, n) for v in (0, 7, 5, "*") for f in range(7) for n in (4, 5, 6, 7, [1] * 5, "x")],
        lambda m: m.croniter.value_alias([], 2), lambda m: m.croniter._get_nth_weekday_of_month(2024, 13, 1),
        lambda m: [m.croniter._get_nth_weekday_of_month(y, mo, w) for y in range(1999, 2005) for mo in range(1, 13) for w in range(7)],
        lambda m: [m.croniter._get_nearest_weekday(y, mo, w) for y in range(1999, 2005) for mo in range(1, 13) for w in range(1, 32)],
        lambda m: [getattr(m, k) if not k.startswith(("Cron", "cron", "date")) else k for k in m.__all__],
        lambda m: [type(getattr(m.cron_m, k)).__name__ + repr(getattr(m.cron_m, k))[:3000] for k in "M_ALPHAS DOW_ALPHAS DAYS WEEKDAYS MONTHS CRON_FIELDS UNIX_FIELDS SECOND_FIELDS YEAR_FIELDS UNIX_CRON_LEN SECOND_CRON_LEN YEAR_CRON_LEN VALID_LEN_EXPRESSION DOW_FIELD EPOCH step_search_re star_step_re start_step_re only_int_re field_re star_or_int_re special_dow_re nearest_weekday_re re_star hash_expression_re".split()],
        lambda m: [repr(getattr(m.croniter, k)) for k in "MONTHS_IN_YEAR RANGES ALPHACONV LOWMAP LEN_MEANS_ALL DAYS_IN_MONTH".split()],
        lambda m: [m.cron_m.HashExpander(m.croniter).do(i, t, b"zz", *r) for i in range(7) for t in "hr" for r in ((), (9, 2))],
        lambda m: [m.cron_m.HashExpander(m.croniter).expand("", i, e, b"zz") for i in range(7) for e in ("h", "r", "h/3", "h(1-5)", "h(2-9)/3", "x", "*") if i not in (3, 6) or "(" not in e],
        lambda m: m.cron_m.HashExpander(m.croniter).expand("", 0, "h"), lambda m: m.cron_m.HashExpander(m.croniter).expand("", 0, "h(5-1)", b""),
        lambda m: m.cron_m.HashExpander(m.croniter).match("", 0, "h/5").groupdict(), lambda m: list(m.croniter_range(1, d0, "* * * * *")),
        lambda m: list(m.croniter_range("a", "b", "* * * * *")), lambda m: list(m.croniter_range(1, 2.5, "bad")), lambda m: [m.datetime_to_timestamp(d0), m.datetime_to_timestamp(d0.replace(tzinfo=timezone(timedelta(hours=3))))],
    ]
    for i, f in enumerate(api):
        check("api", f, i)

    def custom(m):
        class Lucky:
            def __init__(self, cron): pass
            def expand(self, efl, idx, expr, hash_id=None, **kw): return "7" if expr == "lucky" else expr
        m.cron_m.EXPANDERS["lucky"] = Lucky
        try: return [m.croniter.expand("lucky h * * *", hash_id="a"), walk(m, "lucky * * * *", d0, 3)]
        finally: del m.cron_m.EXPANDERS["lucky"]
    check("api", custom, "EXPANDERS")


odd_calls()
parse_cases(expr, 6000, "parse")
parse_cases(lambda: expr(.25), 4000, "parse wild")
parse_cases(junk, 6000, "parse junk")
times(6000, "naive", False)
times(6000, "zones", True)
ranges(2500)
for g in cases:
    print(f"{g:12} {cases[g]:7} cases {bad[g]:5} differ {raised[g]:7} raise in the original")
print("total", sum(cases.values()), "differ", sum(bad.values()))
raise SystemExit(bool(bad))
