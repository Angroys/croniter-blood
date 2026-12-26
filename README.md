# croniter-blood: a Python croniter alternative in Blood for cron expression scheduling

croniter-blood is an independent port of [croniter](https://github.com/pallets-eco/croniter) 8.0.1 in [Blood](https://github.com/anomalyco/blood) that computes next and previous run times of cron expressions with the same names, arguments, results and errors. It is for Python users on Apple silicon Macs who evaluate many cron expressions or long schedules and want faster iteration and lower memory use without changing `import croniter` code. The parsing and search logic run in Blood with no required dependencies, while Python handles argument checks, `tzinfo` offsets and random `R` fields; it has been built and tested only on Apple silicon macOS.

    from croniter_blood import croniter, croniter_range
    croniter("*/5 * * * *", datetime(2024, 1, 1)).get_next(datetime)

The parsing and the search are in Blood (`src/`). `croniter_blood/croniter.py` checks arguments, makes the Python
objects, and answers what only Python knows: the offsets of a `tzinfo` and random numbers for `R` fields. It has
no dependencies, and uses pytz only when you pass a pytz timezone.

Part of [Mac on Blood](https://github.com/Angroys/mac-on-blood), a collection of open source tools and Python libraries rebuilt in Blood.

## Install

Needs a Mac with Apple silicon, macOS 15 or later. No compiler, no Blood and no setup. Download the `.whl` file from the
[latest release](../../releases/latest), then:

```sh
pip install croniter_blood-8.0.1-py3-none-macosx_15_0_arm64.whl
```

Your code stays the same: `import croniter` now uses this version, whether or not the original is installed.

- `BLOOD_OFF=croniter` in the environment uses the original for one run, if it is installed.
- `pip uninstall croniter-blood` brings the original back.

The original's own tests, run on the installed package with `import croniter` unchanged: 313 of 313 pass.
In one mixed task with equal results it took 0.158 ms, the original 0.605 ms, with a peak memory of 26 MB against 31 MB
(fastest runs, Python 3.13, M4 Mac). More cases, also slower ones, are under the measurements below.

## Build

Needs Blood 0.0.23, Clang 16 or later, and Python 3.11 or later. Built and tested only on an Apple silicon Mac
with Python 3.15.

    BLOOD=/path/to/blood ./build.sh
    pip install .

## Test

With croniter 8.0.1, pytz and python-dateutil installed:

    python run_original_tests.py     # croniter's own suite, run on this package
    python compare.py 1 1            # generated input: seed, scale
    python bench.py
    python memory.py croniter_blood walk

- croniter's own suite: 313 of 313 pass.
- Comparison: 393,704 generated cases (four seeds at scale 1.5). All match except one fixed case, counted once per seed: passing
  text as the ends of `croniter_range` raises the same `TypeError` with slightly different words.

## Missing

- Changing `RANGES`, `ALPHACONV`, `LOWMAP`, `LEN_MEANS_ALL` or `MONTHS_IN_YEAR`, in a subclass or in place,
  raises `NotImplementedError`.
- Changing a parsed schedule (`expanded`, `nth_weekday_of_month`, ...) works, but values a cron field cannot
  hold raise `NotImplementedError`.
- Private methods of the original (`_calc`, `_calc_next`, `_alphaconv`, `_get_next_nearest_diff`, ...) do not
  exist, so a subclass that overrides one has no effect.
- With an extra entry in `EXPANDERS`, all fields are expanded before the first is checked, so an expression with
  two mistakes can report the other one.

## Measurements

Apple silicon, Python 3.15, medians of 9 runs, both versions in one process, Python objects included.

| Task | croniter | croniter-blood |
|---|---|---|
| Create, next run (naive) | 0.0159 ms | 0.0043 ms |
| Create, next run (New York) | 0.0181 ms | 0.0068 ms |
| 5,000 expressions: create, next run | 83.8 ms | 21.1 ms |
| 20,000 runs in a row, datetimes | 71.8 ms | 10.0 ms |
| 5,000 runs in a row, New York | 38.8 ms | 16.6 ms |
| `croniter_range`, 5 years, naive | 230.2 ms | 27.9 ms |
| `croniter_range`, 1 year, New York | 64.7 ms | 34.3 ms |
| 5,000 `is_valid` | 46.6 ms | 10.8 ms |
| 5,000 `match` | 111.5 ms | 27.5 ms |

For naive times and fixed offsets, repeated `get_next` calls fetch up to 64 results at a time. Without that,
20,000 runs in a row take 25.4 ms instead of 10.0. Peak memory is 27.5 MB against 32.3 MB for the range task, and
39.6 against 60.8 with 20,000 objects alive.

## Credit

croniter is by Matsumoto Taichi, kiorky, Ash Berlin-Taylor, Jarek Potiuk and contributors, under the MIT licence.
This port keeps that licence and notice: see `LICENSE`.

## Questions

### Can croniter-blood replace the Python croniter package?

On macOS 15 or later with Apple silicon, it passes all 313 tests from croniter 8.0.1 and works with existing import croniter code without changes. It cannot replace croniter on other platforms because it is built and tested only on Apple silicon Macs, and it does not support changing RANGES, ALPHACONV, LOWMAP, LEN_MEANS_ALL or MONTHS_IN_YEAR, setting out-of-range values on parsed schedules, or overriding private methods like _calc or _calc_next. With an extra entry in EXPANDERS, all fields expand before the first is checked, so an expression with two mistakes can report a different one.

### How much faster is croniter-blood than Python croniter?

In measurements by this project on Apple silicon with Python 3.15, creating and finding the next run for 5,000 expressions took 21.1 ms versus 83.8 ms in croniter, and 20,000 consecutive datetime runs took 10.0 ms versus 71.8 ms (25.4 ms without 64-result batching). A 5-year naive croniter_range took 27.9 ms versus 230.2 ms, and a 1-year New York range took 34.3 ms versus 64.7 ms. Peak memory was 27.5 MB versus 32.3 MB for the range task and 39.6 MB versus 60.8 MB with 20,000 objects alive.

### Does croniter-blood support timezones and pytz like croniter?

Yes, the Python layer handles tzinfo offsets and uses pytz only when you pass a pytz timezone, while requiring no other dependencies. You can switch back to the original croniter for one run by setting BLOOD_OFF=croniter in the environment, or restore it permanently with pip uninstall croniter-blood.
