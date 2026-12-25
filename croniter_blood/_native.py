"""The calls into _core.dylib, which is written in Blood (see ../src)."""
import ctypes
import os
import struct
import sys

# PyDLL keeps the interpreter lock: every call is short, and releasing it costs more than most of them.
_lib = ctypes.PyDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_core.dylib"))
_text, _len, _i64, _ptr = ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int64, ctypes.c_void_p


def _bind(name, *args):
    f = getattr(_lib, name)
    f.argtypes, f.restype = args, _i64
    return f


_parse = _bind("cb_parse", _text, _len, _text, _len, _text, _len, _text, _len, _text, _len, _ptr, _len)
_unhash = _bind("cb_unhash", _text, _len, _i64, _text, _len, _text, _len, _ptr, _len)
walk = _bind("cb_walk", _text, _len, _i64, _i64, _i64, _ptr, _len)
zoned = _bind("cb_zoned", _text, _len, _ptr, _len)
crc = _bind("cb_crc", _text, _len)
first_weekday = _bind("cb_first_weekday", _i64, _i64, _i64)
nearest_weekday = _bind("cb_nearest_weekday", _i64, _i64, _i64)

HAS_HASH, SECOND_FIRST, FROM_START, STRICT, RESCUE, SPLIT_ONLY, PRE_EXPANDED = 1, 2, 4, 8, 16, 32, 64
OK, BAD_CRON, NOT_ALPHA, MIXED_NTH, NEED_RANDOM, NEED_CLOCK, NEED_LEAP, INT_TOO_LONG, _NEED_ROOM, NOT_HASHED = range(10)

State = _i64 * 40
Walls = _i64 * 64
_BYTES = ctypes.c_char * 1024
_buffers = []  # append and pop are atomic, so threads can share this
_NO_CLOCK = (0,) * 7


def _call(f, args, flags, leap, clock, drawn, size):
    limit = sys.get_int_max_str_digits() if size > 600 else 0
    known = clock is not None
    settings = struct.pack(f"{12 + len(drawn)}q", flags, limit, leap, known, *(clock or _NO_CLOCK), len(drawn), *drawn)
    try:
        out = _buffers.pop()
    except IndexError:
        out = _BYTES()
    r = f(*args, settings, 12 + len(drawn), out, 1024)
    kind, n = r >> 32, r & 0xFFFFFFFF
    if kind == _NEED_ROOM:
        big = ctypes.create_string_buffer(n)
        r = f(*args, settings, 12 + len(drawn), big, n)
        kind, n = r >> 32, r & 0xFFFFFFFF
        data = ctypes.string_at(big, n)
    elif kind in (NEED_RANDOM, NEED_CLOCK, NEED_LEAP, INT_TOO_LONG):
        data = n
    elif r <= 0:  # 0 is what a trap in the core returns
        raise RuntimeError("the Blood core refused the call")
    else:
        data = ctypes.string_at(out, n)
    _buffers.append(out)
    return kind, data


def parse(expr, low, hash_id, pre, flags, leap, clock, drawn):
    """Returns (kind, bytes), or (kind, number) for the questions and for INT_TOO_LONG."""
    args = expr, len(expr), low, len(low), hash_id, len(hash_id), pre, len(pre)
    return _call(_parse, args, flags, leap, clock, drawn, len(expr) + len(pre))


def unhash(text, field, hash_id, flags, drawn):
    return _call(_unhash, (text, len(text), field, hash_id, len(hash_id)), flags, 0, None, drawn, len(text))
