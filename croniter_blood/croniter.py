"""The Python face of croniter-blood: argument checks and Python objects. The cron work is in Blood."""
import calendar
import datetime
import math
import numbers
import operator
import random
import re
import struct
import sys
import traceback as _traceback
from copy import deepcopy as _deepcopy
from time import time
from typing import Literal, Union

from . import _native

ExpandedExpression = list[Union[int, Literal["*", "l"]]]


def is_32bit() -> bool:
    """True when this Python is a 32-bit build."""
    return struct.calcsize("P") == 4 or sys.maxsize <= 2**32


try:
    if is_32bit():
        datetime.datetime.fromtimestamp(3999999999)
    OVERFLOW32B_MODE = False
except OverflowError:
    OVERFLOW32B_MODE = True

UTC_DT = datetime.timezone.utc
EPOCH = datetime.datetime.fromtimestamp(0, UTC_DT)

M_ALPHAS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DOW_ALPHAS = {d: i for i, d in enumerate("sun mon tue wed thu fri sat".split())}

MINUTE_FIELD, HOUR_FIELD, DAY_FIELD, MONTH_FIELD, DOW_FIELD, SECOND_FIELD, YEAR_FIELD = range(7)
UNIX_FIELDS = (0, 1, 2, 3, 4)
SECOND_FIELDS = (0, 1, 2, 3, 4, 5)
YEAR_FIELDS = (0, 1, 2, 3, 4, 5, 6)
DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
WEEKDAYS = "|".join(DOW_ALPHAS)
MONTHS = "|".join(M_ALPHAS)
CRON_FIELDS = {
    "unix": UNIX_FIELDS, "second": SECOND_FIELDS, "year": YEAR_FIELDS,
    5: UNIX_FIELDS, 6: SECOND_FIELDS, 7: YEAR_FIELDS,
}
UNIX_CRON_LEN, SECOND_CRON_LEN, YEAR_CRON_LEN = 5, 6, 7
VALID_LEN_EXPRESSION = {5, 6, 7}
MARKER = object()

# The original's patterns, for code that imports them. Nothing here uses them except HashExpander.match,
# so each is compiled when it is first asked for.
_PATTERNS = {
    "step_search_re": (r"^([^-]+)-([^-/]+)(/(\d+))?$", re.ASCII),
    "star_step_re": (r"^\*(\/.+)$", 0),
    "start_step_re": (r"^(.+)\/(.+)$", 0),
    "only_int_re": (r"^\d+$", re.ASCII),
    "field_re": (r"\S+", re.ASCII),
    "star_or_int_re": (r"^(\d+|\*)$", re.ASCII),
    "special_dow_re": (
        rf"^(?P<pre>((?P<he>(({WEEKDAYS})(-({WEEKDAYS}))?)"
        rf"|(({MONTHS})(-({MONTHS}))?)|(\d+(-(\d+))?)|\w+)#)|l)(?P<last>\d+)$", re.ASCII),
    "nearest_weekday_re": (r"^(?:(\d+)w|w(\d+))$", re.ASCII),
    "re_star": ("[*]", 0),
    "hash_expression_re": (
        r"^(?P<hash_type>h|r)(\((?P<range_begin>\d+)-(?P<range_end>\d+)\))?(\/(?P<divisor>\d+))?$", re.ASCII),
}


def __getattr__(name):
    if name in _PATTERNS:
        value = globals()[name] = re.compile(*_PATTERNS[name])
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_datetime, _date, _timedelta, _timezone = datetime.datetime, datetime.date, datetime.timedelta, datetime.timezone
_EPOCH0 = _datetime(1970, 1, 1)
_MICRO, _MINUTE = _timedelta(microseconds=1), _timedelta(minutes=1)
# From year 2 to year 9998 no offset can push a time off the calendar.
_SAFE_LOW, _SAFE_HIGH = -62104060800, 253370764800


def datetime_to_timestamp(d):
    if d.tzinfo is not None:
        d = d.replace(tzinfo=None) - d.utcoffset()
    return (d - _EPOCH0).total_seconds()


def _micros(delta):
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def _instant(d):
    """A form of `d` that orders by real time, where one tzinfo would order by wall clock."""
    if not isinstance(d, _datetime) or d.utcoffset() is None:
        return d
    return d.astimezone(UTC_DT)


def _nudge(d, delta):
    """Move by real time, keeping the timezone. A plain date becomes a datetime."""
    if not isinstance(d, _datetime):
        return _datetime.combine(d, datetime.time()) + delta if isinstance(d, _date) else d + delta
    if d.utcoffset() is None:
        return d + delta
    return (d.astimezone(UTC_DT) + delta).astimezone(d.tzinfo)


def _exists(d):
    """Does this wall clock time survive a trip through UTC?"""
    there = d.astimezone(UTC_DT).astimezone(d.tzinfo)
    return there.replace(tzinfo=None) == d.replace(tzinfo=None)


def _ask_zone(tz, wall, is_prev):
    """What one wall clock time means in `tz`: the answer for the Blood core, and the datetimes behind it."""
    naive = _EPOCH0 + _timedelta(0, wall)
    localize = getattr(tz, "localize", None)
    if localize is not None:
        import pytz

        def attempt(d):
            try:
                return localize(d, is_dst=None)
            except pytz.NonExistentTimeError:
                return None

        try:
            found = attempt(naive)
        except pytz.AmbiguousTimeError:
            a, b = localize(naive, is_dst=True), localize(naive, is_dst=False)
            return (2, wall, _micros(a.utcoffset()), _micros(b.utcoffset())), (a, b)
        if found is not None:
            offset = _micros(found.utcoffset())
            return (1, wall, offset, offset), (found, found)
        later = naive
        while found is None:
            later += _MINUTE
            found = attempt(later)
        missing = lambda d: attempt(d) is None  # noqa: E731
        start = naive
    else:
        a = naive.replace(tzinfo=tz)
        b = naive.replace(tzinfo=tz, fold=1)
        offset_a, offset_b = a.utcoffset(), b.utcoffset()
        zoneinfo = sys.modules.get("zoneinfo")
        start = b if is_prev else a
        if zoneinfo and type(tz) is zoneinfo.ZoneInfo and _SAFE_LOW < wall < _SAFE_HIGH:
            exists = offset_a >= offset_b  # PEP 495: only in a gap is it the other way round
        else:
            exists = _exists(start)
        if exists:
            return (1, wall, _micros(offset_a), _micros(offset_b)), (a, b)
        found = start + _MINUTE
        while not _exists(found):
            found += _MINUTE
        missing = lambda d: not _exists(d)  # noqa: E731
    low = wall
    if is_prev:
        # Tell the core where the gap starts, so that it need not ask about each time in it.
        try:
            while missing(start - _MINUTE):
                start -= _MINUTE
                low -= 60
        except (OverflowError, ValueError, LookupError):
            pass
        except Exception as exc:
            if type(exc).__name__ != "AmbiguousTimeError":
                raise
    end = _micros(found.replace(tzinfo=None) - _EPOCH0) // 1000000
    return (0, end, _micros(found.utcoffset()), low), (found, found)


class CroniterError(ValueError):
    """Base of croniter's errors"""


class CroniterBadTypeRangeError(TypeError):
    """An argument of the wrong type, or a range with ends of different types"""


class CroniterBadCronError(CroniterError):
    """The cron expression has bad syntax, an unknown value or one out of range"""


class CroniterUnsupportedSyntaxError(CroniterBadCronError):
    """The syntax is valid, but the result would likely be wrong"""


class CroniterBadDateError(CroniterError):
    """No next or previous run time was found"""


class CroniterNotAlphaError(CroniterBadCronError):
    """The cron expression has an invalid day or month name"""


_CODES = {"*": 65535, "l": 65534}
_NAMES = {65535: "*", 65534: "l"}


def _decode(record):
    """The four public views of a parsed schedule."""
    n, _, pairs, near, *counts = struct.unpack_from("<BB9H", record)
    values = struct.unpack_from(f"<{sum(counts)}H", record, 20)
    expanded, at = [], 0
    for c in counts[:n]:
        expanded.append([_NAMES.get(v, v) for v in values[at:at + c]])
        at += c
    at = 20 + 2 * at
    nth = {}
    for i in range(at, at + 2 * pairs, 2):
        nth.setdefault(record[i], set()).add(record[i + 1] or "l")
    at += 2 * pairs
    return expanded, nth, record[at + near:].decode("utf-8", "surrogatepass").split(" "), set(record[at:at + near])


def _encode(expanded, nth, expressions, nearest):
    """The record for views that the caller has changed."""
    try:
        fields = [[_CODES[v] if isinstance(v, str) else operator.index(v) for v in f] for f in expanded]
        pairs = []
        for day, counts in nth.items():
            for d in range(7) if day == "*" else (day,):
                pairs += [x for c in counts for x in (d, 0 if c == "l" else c)]
        if not 5 <= len(fields) <= 7 or not all(fields) or any(not 0 <= x <= 5 for x in pairs[1::2]):
            raise ValueError
        if any(v > 9999 and v < 65534 for f in fields for v in f):
            raise ValueError
        starred = any(expressions[i].startswith("*") for i in (DAY_FIELD, DOW_FIELD))
        counts = [len(f) for f in fields] + [0] * (7 - len(fields))
        head = struct.pack("<BB9H", len(fields), starred, len(pairs) // 2, len(nearest), *counts)
        flat = [v for f in fields for v in f]
        return b"".join((head, struct.pack(f"<{len(flat)}H", *flat), bytes(pairs), bytes(nearest),
                         " ".join(expressions).encode("utf-8", "surrogatepass")))
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, struct.error):
        raise NotImplementedError("croniter-blood cannot run a schedule with these changed values") from None


def _view(index, name):
    def read(self):
        return self._opened()[index]

    def write(self, value):
        self._opened()[index] = value

    return property(read, write, doc=f"The schedule's {name}, as croniter shows it. It can be changed.")


class croniter:
    MONTHS_IN_YEAR = 12
    RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6), (0, 59), (1970, 2099))
    ALPHACONV = ({}, {}, {"l": "l"}, dict(M_ALPHAS), dict(DOW_ALPHAS), {}, {})
    LOWMAP = ({}, {}, {0: 1}, {0: 1}, {7: 0}, {}, {})
    LEN_MEANS_ALL = (60, 24, 31, 12, 7, 60, 130)
    DAYS_IN_MONTH = dict(enumerate(DAYS, 1))

    def __init__(self, expr_format, start_time=None, ret_type=float, day_or=True, max_years_between_matches=None,
                 is_prev=False, hash_id=None, implement_cron_bug=False, second_at_beginning=False,
                 expand_from_start_time=False):
        self._ret_type = ret_type
        self._day_or = day_or
        self._implement_cron_bug = implement_cron_bug
        self.second_at_beginning = bool(second_at_beginning)
        self._expand_from_start_time = expand_from_start_time
        hash_id = _hash_bytes(hash_id)

        years = max_years_between_matches
        self._max_years_btw_matches_explicitly_set = years is not None
        if years is None:
            years = 50
        elif isinstance(years, bool) or not isinstance(years, int):
            raise TypeError("max_years_between_matches must be an int >= 1 or None, "
                            f"not {type(years).__name__} (got {years!r})")
        elif years < 1:
            raise ValueError(f"max_years_between_matches must be an int >= 1 or None (got {years!r})")
        self._max_years_between_matches = years

        self.tzinfo = None
        self.start_time = self.dst_start_time = self.cur = 0.0
        self.set_current(time() if start_time is None else start_time, force=True)

        self._views = self._seen = self._run = self._run_cur = None
        self._run_at = 0
        anchor = (self.dst_start_time, self.tzinfo) if expand_from_start_time else (None, None)
        self._record = _read(type(self), expr_format, hash_id, second_at_beginning, *anchor)
        self.fields = CRON_FIELDS[self._record[0]]
        self._is_prev = is_prev

    # The parsed schedule stays in Blood's own form until somebody asks to see it. From then on the lists
    # belong to the caller too, so they are checked for changes before each search.
    expanded = _view(0, "values, field by field")
    nth_weekday_of_month = _view(1, "weekdays with # or L")
    expressions = _view(2, "fields as text")
    nearest_weekday = _view(3, "days with W")

    def _opened(self):
        if self._views is None:
            self._views = list(_decode(self._record))
            self._seen = _deepcopy(self._views)
        return self._views

    def _sync(self):
        if self._views != self._seen:
            self._record = _encode(*self._views)
            self._seen = _deepcopy(self._views)

    def get_next(self, ret_type=None, start_time=None, update_current=True):
        return self._get_next(ret_type, start_time, False, update_current)

    def get_prev(self, ret_type=None, start_time=None, update_current=True):
        return self._get_next(ret_type, start_time, True, update_current)

    def get_current(self, ret_type=None):
        if issubclass(ret_type or self._ret_type, _datetime):
            return self.timestamp_to_datetime(self.cur)
        return self.cur

    def set_current(self, start_time, force=True):
        if start_time is not None and (force or self.cur is None):
            if isinstance(start_time, _datetime):
                self.tzinfo = start_time.tzinfo
                start_time = datetime_to_timestamp(start_time)
            elif not isinstance(start_time, numbers.Real):
                raise CroniterBadTypeRangeError(
                    "start_time must be a datetime or a UNIX timestamp (a real number), "
                    f"not {type(start_time).__name__!r}")
            self.start_time = self.dst_start_time = self.cur = start_time
        return self.cur

    @staticmethod
    def datetime_to_timestamp(d):
        """Seconds since 1970-01-01 UTC. A naive datetime counts as UTC."""
        return datetime_to_timestamp(d)

    _datetime_to_timestamp = datetime_to_timestamp

    def timestamp_to_datetime(self, timestamp, tzinfo=MARKER):
        """The datetime of a UNIX timestamp, in this object's timezone unless `tzinfo` says otherwise."""
        if tzinfo is MARKER:
            tzinfo = self.tzinfo
        if OVERFLOW32B_MODE:
            result = EPOCH + _timedelta(seconds=timestamp)
        else:
            result = _datetime.fromtimestamp(timestamp, UTC_DT)
        return result.astimezone(tzinfo) if tzinfo else result.replace(tzinfo=None)

    _timestamp_to_datetime = timestamp_to_datetime

    def _get_next(self, ret_type=None, start_time=None, is_prev=None, update_current=None):
        if start_time is not None:
            if self._expand_from_start_time:
                raise ValueError("start_time is not supported when using expand_from_start_time = True.")
            self.set_current(start_time, force=True)
        if is_prev is None:
            is_prev = self._is_prev
        self._is_prev = is_prev
        ret_type = ret_type or self._ret_type
        as_date = issubclass(ret_type, _datetime)
        if not as_date and not issubclass(ret_type, float):
            raise TypeError("Invalid ret_type, only 'float' or 'datetime' is acceptable.")
        if self._seen is not None:
            self._sync()

        flags = (1 if is_prev else 0) | (2 if self._day_or else 0) | (4 if self._implement_cron_bug else 0)
        years = min(self._max_years_between_matches, 20000)
        tz = self.tzinfo
        if not tz or type(tz) is _timezone:
            wall, offset = self._steady(flags, years, tz)
            if wall is not None:
                timestamp = wall - offset if offset else float(wall)
                if update_current or update_current is None:
                    self.cur = self._run_cur = timestamp
                    self._run_at += 1
                if not as_date:
                    return timestamp
                result = _EPOCH0 + _timedelta(0, wall)
                return result.replace(tzinfo=tz, fold=1 if is_prev else 0) if tz else result
        result, timestamp = self._shifting(flags, years, tz)
        if update_current or update_current is None:
            self.cur = timestamp
        return result if as_date else timestamp

    __next__ = next = _get_next

    def _steady(self, flags, years, tz):
        """The next wall time (s) on a clock that never changes its offset (s), found some way ahead at a time."""
        cur = self.cur
        run = self._run
        record = self._record
        if (run is not None and cur is self._run_cur and run[0] is record and run[1] == flags
                and run[2] == years and run[3] is tz):
            walls, offset = run[4], run[5]
            if self._run_at < len(walls):
                return walls[self._run_at], offset
            now, count = walls[-1] * 1000000, min(len(walls) * 4, 64)
        else:
            offset, count = 0, 1
            if tz:
                offset = _micros(tz.utcoffset(None)) / 1000000
            if (type(cur) is float or type(cur) is int) and _SAFE_LOW < cur < _SAFE_HIGH and cur == int(cur):
                now = int(cur) * 1000000
            else:
                now = _micros(self.timestamp_to_datetime(cur, None) - _EPOCH0)
            if tz:
                now += int(offset * 1000000)
        out = _native.Walls()
        n = _native.walk(record, len(record), now, flags, years, out, count)
        if n < 0:
            raise RuntimeError("the Blood core refused the schedule")
        walls = out[:n]
        if tz and not (n and offset == int(offset) and _SAFE_LOW < now // 1000000 < _SAFE_HIGH
                       and _SAFE_LOW < walls[0] < _SAFE_HIGH and _SAFE_LOW < walls[-1] < _SAFE_HIGH):
            return None, None  # near the ends of the calendar, or an odd offset: take the careful way
        if not n:
            raise CroniterBadDateError("failed to find prev date" if flags & 1 else "failed to find next date")
        self._run = (record, flags, years, tz, walls, offset)
        self._run_at = 0
        return walls[0], offset

    def _shifting(self, flags, years, tz):
        """The same on a clock with offset changes: Blood searches, and asks about each wall time it needs."""
        is_prev = bool(flags & 1)
        now = self.timestamp_to_datetime(self.cur)
        state = _native.State()
        if hasattr(tz, "localize"):
            flags |= 8
        state[0:4] = [_micros(now.replace(tzinfo=None) - _EPOCH0), _micros(now.utcoffset()), flags, years]
        record = self._record
        answers, dates = {}, {}
        while (code := _native.zoned(record, len(record), state, 40)) == 3:
            for at in 8, 24:
                if state[at + 1]:
                    continue
                wall = state[at + 2]
                answer = answers.get(wall)
                if answer is None:
                    try:
                        answer, pair = _ask_zone(tz, wall, is_prev)
                    except (OverflowError, ValueError):
                        answer = (-1, 0, 0, 0)
                    else:
                        if answer[0] or answer[1] not in dates:
                            dates[answer[1]] = pair
                    answers[wall] = answer
                state[at + 3:at + 7] = answer
        if code == 1:
            raise CroniterBadDateError("failed to find prev date" if is_prev else "failed to find next date")
        if code == 2:
            raise AssertionError
        if code:
            raise RuntimeError("the Blood core refused the schedule")
        result = dates[state[5]][state[6]]
        if _SAFE_LOW < state[5] < _SAFE_HIGH:
            return result, state[7] / 1000000
        return result, datetime_to_timestamp(result)

    def _all(self, is_prev, ret_type, start_time, update_current):
        try:
            while True:
                self._is_prev = is_prev
                yield self._get_next(ret_type=ret_type, start_time=start_time, update_current=update_current)
                start_time = None
        except CroniterBadDateError:
            if not self._max_years_btw_matches_explicitly_set:
                raise

    def all_next(self, ret_type=None, start_time=None, update_current=None):
        """A generator of the run times that follow."""
        yield from self._all(False, ret_type, start_time, update_current)

    def all_prev(self, ret_type=None, start_time=None, update_current=None):
        """A generator of the run times before."""
        yield from self._all(True, ret_type, start_time, update_current)

    def iter(self, *args, **kwargs):
        return (self.all_prev if self._is_prev else self.all_next)(*args, **kwargs)

    def __iter__(self):
        return self

    @staticmethod
    def _get_nth_weekday_of_month(year, month, day_of_week):
        r = _native.first_weekday(year, month, day_of_week)
        if r < 0:
            _date(year, month, 1)  # raises what is wrong
        return tuple(range(r // 100, r % 100 + 1, 7))

    @staticmethod
    def _get_nearest_weekday(year, month, day):
        r = _native.nearest_weekday(year, month, day)
        if r < 0:
            _date(year, month, day)
        return r

    @classmethod
    def value_alias(cls, val, field_index, len_expressions=UNIX_CRON_LEN):
        """0 for weekday 7. Day and month 0 become 1 only outside the 5, 6 and 7 field forms."""
        if isinstance(len_expressions, (list, dict, tuple, set)):
            len_expressions = len(len_expressions)
        aliases = cls.LOWMAP[field_index]
        if val in aliases and not (field_index in (DAY_FIELD, MONTH_FIELD) and len_expressions in (5, 6, 7)):
            return aliases[val]
        return val

    @classmethod
    def _expand(cls, expr_format, hash_id=None, second_at_beginning=False, from_timestamp=None,
                from_timestamp_tz=None, strict=False, strict_year=None, day_or=True):
        return _decode(_read(cls, expr_format, hash_id, second_at_beginning, from_timestamp, from_timestamp_tz,
                             strict, strict_year, day_or))

    @classmethod
    def expand(cls, expr_format, hash_id=None, second_at_beginning=False, from_timestamp=None,
               from_timestamp_tz=None, strict=False, strict_year=None, day_or=True):
        """The allowed values of each field, and a dict of the weekdays given with # or L.

        >>> croniter.expand('0-2,10 * l * 2#3')
        ([[0, 1, 2, 10], ['*'], ['l'], ['*'], [2]], {2: {3}})
        """
        try:
            return cls._expand(expr_format, hash_id, second_at_beginning, from_timestamp, from_timestamp_tz,
                               strict, strict_year, day_or)[:2]
        except ValueError as exc:
            if isinstance(exc, CroniterError):
                raise
            raise CroniterBadCronError(_traceback.format_exc())

    @classmethod
    def is_valid(cls, expression, hash_id=None, encoding="UTF-8", second_at_beginning=False, strict=False,
                 strict_year=None, day_or=True):
        hash_id = _hash_bytes(hash_id, encoding)
        try:
            _read(cls, expression, hash_id, second_at_beginning, None, None, strict, strict_year, day_or)
        except (ValueError, CroniterBadTypeRangeError):
            return False
        return True

    @classmethod
    def match(cls, cron_expression, testdate, day_or=True, second_at_beginning=False, precision_in_seconds=None,
              hash_id=None):
        return cls.match_range(cron_expression, testdate, testdate, day_or, second_at_beginning,
                               precision_in_seconds, hash_id=hash_id)

    @classmethod
    def match_range(cls, cron_expression, from_datetime, to_datetime, day_or=True, second_at_beginning=False,
                    precision_in_seconds=None, hash_id=None):
        if isinstance(to_datetime, (float, int)):
            to_datetime = _datetime.fromtimestamp(to_datetime, UTC_DT).replace(tzinfo=None)
        if isinstance(from_datetime, (float, int)):
            from_datetime = _datetime.fromtimestamp(from_datetime, UTC_DT).replace(tzinfo=None)
        cron = cls(cron_expression, to_datetime, ret_type=_datetime, day_or=day_or,
                   second_at_beginning=second_at_beginning, hash_id=hash_id)
        end = cron.get_current(_datetime)
        if not end.microsecond:
            end += _MICRO
        cron.set_current(end, force=True)
        try:
            fired = cron.get_prev()
        except CroniterBadDateError:
            return False
        if precision_in_seconds is None:
            precision_in_seconds = 1 if cron._record[0] > UNIX_CRON_LEN else 60
        allowed = (to_datetime - from_datetime).total_seconds() + precision_in_seconds
        return (max(end, fired) - min(end, fired)).total_seconds() < allowed


def _hash_bytes(hash_id, encoding="UTF-8"):
    if hash_id is None or isinstance(hash_id, bytes):
        return hash_id
    if not isinstance(hash_id, str):
        raise TypeError("hash_id must be bytes or UTF-8 string")
    return hash_id.encode(encoding)


_TABLES = _deepcopy((croniter.RANGES, croniter.ALPHACONV, croniter.LOWMAP, croniter.LEN_MEANS_ALL))


def _read(cls, expr, hash_id, second_first, anchor=None, anchor_tz=None, strict=False, strict_year=None, day_or=True):
    """Parse in Blood. Python answers what only it knows: random numbers, a timezone's clock, `strict_year`."""
    if not isinstance(expr, str):
        raise CroniterBadTypeRangeError(f"expr_format must be a str, not {type(expr).__name__!r}")
    hash_id = _hash_bytes(hash_id)
    if (cls.RANGES, cls.ALPHACONV, cls.LOWMAP, cls.LEN_MEANS_ALL) != _TABLES or cls.MONTHS_IN_YEAR != 12:
        raise NotImplementedError("croniter-blood does not support changed RANGES, ALPHACONV, LOWMAP, "
                                  "LEN_MEANS_ALL or MONTHS_IN_YEAR")
    raw = expr.encode("utf-8", "surrogatepass")
    low = raw.lower() if expr.isascii() else expr.lower().encode("utf-8", "surrogatepass")
    flags = _native.RESCUE if day_or else 0
    if hash_id is not None:
        flags |= _native.HAS_HASH
    if second_first:
        flags |= _native.SECOND_FIRST
    if anchor is not None:
        flags |= _native.FROM_START
    if strict:
        flags |= _native.STRICT
    leap, clock, drawn, pre = 2 if strict_year is None else -1, None, (), b""
    if len(EXPANDERS) != 1 or EXPANDERS.get("hash") is not HashExpander:
        pre = _run_expanders(cls, raw, low, hash_id, flags, anchor)
        flags |= _native.PRE_EXPANDED
    while True:
        kind, data = _native.parse(raw, low, hash_id or b"", pre, flags, leap, clock, drawn)
        if kind == _native.OK:
            return data
        if kind == _native.NEED_RANDOM:
            drawn += (random.randint(0, 0xFFFFFFFF),)
        elif kind == _native.NEED_CLOCK:
            d = _datetime.fromtimestamp(int(anchor), tz=anchor_tz or UTC_DT)
            clock = d.minute, d.hour, d.day, d.month, d.isoweekday() % 7, d.second, d.year
        elif kind == _native.NEED_LEAP:
            if isinstance(strict_year, int):
                leap = int(calendar.isleap(strict_year))
            else:
                leap = int(any(calendar.isleap(y) for y in strict_year))
        elif kind == _native.INT_TOO_LONG:
            int("9" * data)  # raises Python's own error
            raise ValueError("Exceeds the limit for integer string conversion")
        else:
            break
    if kind == _native.MIXED_NTH:
        nth = {}
        for i in range(2, len(data), 2):
            nth.setdefault(data[i], set()).add(data[i + 1] or "l")
        # Built in the same steps as the original, because the message shows the set's own order.
        days = set(["*"] * (data[0] >> 7) + [d for d in range(7) if data[0] >> d & 1]).difference(nth.keys())
        days.discard("*")
        days |= {d for d in range(7) if data[1] >> d & 1} & nth.keys()
        raise CroniterUnsupportedSyntaxError(
            "day-of-week field does not support mixing literal values and nth day of week syntax."
            f"  Cron: '{expr}'    dow={days} vs nth={nth}")
    error = CroniterNotAlphaError if kind == _native.NOT_ALPHA else CroniterBadCronError
    raise error(data.decode("utf-8", "surrogatepass"))


def _run_expanders(cls, raw, low, hash_id, flags, anchor):
    """Someone has changed EXPANDERS: run them on every field, and give Blood the results."""
    kind, data = _native.parse(raw, low, b"", b"", flags | _native.SPLIT_ONLY, 0, None, ())
    if kind != _native.OK:
        raise CroniterBadCronError(data.decode("utf-8", "surrogatepass"))
    text = data.decode("utf-8", "surrogatepass")
    done = []
    for index, expr in enumerate(text.split(" ")):
        for expander in EXPANDERS.values():
            expr = expander(cls).expand(text, index, expr, hash_id=hash_id, from_timestamp=anchor)
        done.append(expr.replace("\0", "\1") + "\0")
    return "".join(done).encode("utf-8", "surrogatepass")


def _kind(value):
    """Bounds of one kind can be compared: numbers, datetimes, plain dates."""
    for kind, types in (float, (int, float)), (_datetime, _datetime), (_date, _date):
        if isinstance(value, types):
            return kind
    return type(value)


def croniter_range(start, stop, expr_format, ret_type=None, day_or=True, exclude_ends=False, _croniter=None,
                   second_at_beginning=False, expand_from_start_time=False, hash_id=None):
    """Like range(), with a cron expression as the step: every run time from `start` to `stop`.

    Both ends count unless `exclude_ends` is true. With `start` after `stop` it runs backwards.
    """
    if type(start) is not type(stop) and _kind(start) != _kind(stop):
        raise CroniterBadTypeRangeError(f"The start and stop must be same type.  {type(start)} != {type(stop)}")
    natural = _datetime
    if isinstance(start, (float, int)):
        start, stop = (_datetime.fromtimestamp(t, UTC_DT).replace(tzinfo=None) for t in (start, stop))
        natural = float
    if ret_type is None:
        ret_type = natural
    elif not (isinstance(ret_type, type) and issubclass(ret_type, (float, _datetime))):
        raise TypeError("Invalid ret_type, only 'float' or 'datetime' is acceptable.")
    forward = _instant(start) < _instant(stop)
    anchor = start
    if isinstance(start, _date) and not isinstance(start, _datetime):
        anchor = _datetime.combine(start, datetime.time())
    if not exclude_ends:
        out = _MICRO if forward else -_MICRO
        start, stop = _nudge(start, -out), _nudge(stop, out)
    cron = (_croniter or croniter)(
        expr_format, anchor, ret_type=_datetime, day_or=day_or,
        max_years_between_matches=math.floor(abs(stop.year - start.year)) + 1,
        second_at_beginning=second_at_beginning, expand_from_start_time=expand_from_start_time, hash_id=hash_id)
    cron.set_current(start, force=True)
    end = _instant(stop)
    step = cron.get_next if forward else cron.get_prev
    as_float = issubclass(ret_type, float)
    try:
        while True:
            found = step()
            at = _instant(found)
            if not (at < end if forward else at > end):
                return
            yield cron.get_current(float) if as_float else found
    except CroniterBadDateError:
        return


class HashExpander:
    """Turns H and R fields into plain cron text."""

    def __init__(self, cronit):
        self.cron = cronit

    def do(self, idx, hash_type="h", hash_id=None, range_end=None, range_begin=None):
        """A number of the range (by default the field's own) picked by the hash, or at random for "r"."""
        low, high = self.cron.RANGES[idx]
        range_end = high if range_end is None else range_end
        range_begin = low if range_begin is None else range_begin
        if hash_type == "r":
            crc = random.randint(0, 0xFFFFFFFF)
        else:
            view = bytes(memoryview(hash_id))
            crc = _native.crc(view, len(view))
        return (crc >> idx) % (range_end - range_begin + 1) + range_begin

    def match(self, efl, idx, expr, hash_id=None, **kw):
        pattern = globals().get("hash_expression_re") or __getattr__("hash_expression_re")
        return pattern.match(expr)

    def expand(self, efl, idx, expr, hash_id=None, match="", **kw):
        """`expr` as plain cron text, or `expr` itself when it is neither H nor R."""
        if match == "":
            text = expr
        elif not match:
            return expr
        else:
            text = match.string
        flags = _native.HAS_HASH if hash_id is not None else 0
        if kw.get("from_timestamp") is not None:
            flags |= _native.FROM_START
        drawn = ()
        while True:
            kind, data = _native.unhash(text.encode("utf-8", "surrogatepass"), idx, hash_id or b"", flags, drawn)
            if kind != _native.NEED_RANDOM:
                break
            drawn += (random.randint(0, 0xFFFFFFFF),)
        if kind == _native.NOT_HASHED:
            return expr
        if kind != _native.OK:
            raise CroniterBadCronError(data.decode("utf-8", "surrogatepass"))
        return data.decode()


EXPANDERS = {"hash": HashExpander}
