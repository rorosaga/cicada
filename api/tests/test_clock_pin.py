"""The pinned test clock (2026-12-06: dev's full CI went red right after UTC midnight).

The failures were one class: a test file read `date.today()` once at import (`TODAY = date.today()`), then ran code that
read the wall clock again at run time, beside fixture dates written as literals. Whenever the day turned between the two
(CI collects, then runs ten minutes later) or the literals fell behind the real date, the numbers moved: decay values,
`KeyError` on a page the fixture dated "today", a report on 12-06 where the test expected 12-05.

The rule: a test file that says "today" opts in with `pytestmark = pytest.mark.usefixtures("pinned_clock")` and takes its
day from `_clock.PINNED_DAY`; nothing at import time may read the wall clock. This file proves the pin works and fails when
a new file reads the wall clock at import without it. (A lint cannot see a clock read inside a test body; that is what the
pin and `CICADA_TEST_NOW` are for. See `_clock.py`.)
"""
from __future__ import annotations

import ast
import datetime
import sys
import threading
import time
import types
from datetime import date
from datetime import datetime as dt_cls
from pathlib import Path

import pytest

from api.tests import _clock

TESTS = Path(__file__).parent
WALL_CLOCK_READS = {("date", "today"), ("datetime", "now"), ("datetime", "utcnow"), ("datetime", "today")}


def _import_time_reads(path: Path) -> list[tuple[int, str]]:
    """Lines of `path` that read the wall clock when the module is imported: module and class bodies, not function bodies."""
    tree = ast.parse(path.read_text())
    found: list[tuple[int, str]] = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                # Defaults are evaluated at import too.
                for default in [*child.args.defaults, *child.args.kw_defaults]:
                    if default is not None:
                        scan(default)
                continue
            scan_node(child)
            walk(child)

    def scan_node(node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            if (node.func.value.id, node.func.attr) in WALL_CLOCK_READS:
                found.append((node.lineno, f"{node.func.value.id}.{node.func.attr}()"))

    def scan(root):
        for node in ast.walk(root):
            scan_node(node)

    walk(tree)
    return found


def test_no_test_file_reads_the_wall_clock_at_import_without_the_pin():
    offenders = []
    for path in sorted(TESTS.glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        reads = _import_time_reads(path)
        if reads and "pinned_clock" not in path.read_text():
            offenders.append(f"{path.name}:{reads[0][0]} {reads[0][1]}")
    assert not offenders, (
        "these files read today's date at import (the 2026-12-06 midnight failure); take the day from "
        "`_clock.PINNED_DAY` and add `pytestmark = pytest.mark.usefixtures(\"pinned_clock\")`:\n  " + "\n  ".join(offenders))


def test_the_lint_sees_an_import_time_read_and_not_one_inside_a_test(tmp_path):
    bad = tmp_path / "test_bad.py"
    bad.write_text("from datetime import date\nTODAY = date.today()\n\nclass K:\n    D = date.today()\n")
    ok = tmp_path / "test_ok.py"
    ok.write_text("from datetime import date\n\ndef test_x():\n    assert date.today()\n")
    assert [line for line, _ in _import_time_reads(bad)] == [2, 5]
    assert _import_time_reads(ok) == []


def test_the_pin_starts_at_the_pinned_instant_and_ticks(pinned_clock):
    assert date.today() == _clock.PINNED_DAY == datetime.date(2026, 12, 5)
    assert dt_cls.now(datetime.timezone.utc) - _clock.PINNED_NOW < datetime.timedelta(seconds=5)
    assert dt_cls.utcnow().date() == _clock.PINNED_DAY and dt_cls.now().tzinfo is None
    t0 = time.time()
    time.sleep(0.02)
    assert 0 < time.time() - t0 < 5 and abs(t0 - _clock.PINNED_NOW.timestamp()) < 5, "it ticks, so a wait loop still ends"


def test_pinned_values_are_real_dates_and_isinstance_holds(pinned_clock):
    assert isinstance(date.today(), datetime.date)
    assert isinstance(dt_cls.now(), dt_cls) and isinstance(dt_cls.now(), date)
    made = dt_cls(2026, 1, 2, 3, 4)
    assert type(made).__name__ == "datetime" and type(made).__module__ == "datetime"
    assert (date.today() - datetime.timedelta(days=1)).isoformat() == "2026-12-04"


def test_a_module_that_imported_the_names_early_is_pinned_and_released(monkeypatch):
    import sys
    import types
    mod = types.ModuleType("clock_probe_mod")
    mod.date, mod.datetime = datetime.date, datetime.datetime
    monkeypatch.setitem(sys.modules, "clock_probe_mod", mod)
    real_date, real_datetime = datetime.date, datetime.datetime
    sub = pytest.MonkeyPatch()
    try:
        _clock.install(sub, "2030-02-28T23:59:59+00:00")
        assert mod.date.today() == real_date(2030, 2, 28)
        assert mod.datetime.now(datetime.timezone.utc).date() in (real_date(2030, 2, 28), real_date(2030, 3, 1))
        # a module first imported while pinned captures the fake; release_strays hands it the real class back
        late = types.ModuleType("clock_probe_late")
        late.date = datetime.date
        monkeypatch.setitem(sys.modules, "clock_probe_late", late)
        _clock.release_strays()
        assert late.date is real_date
    finally:
        sub.undo()
    assert datetime.date is real_date and datetime.datetime is real_datetime
    assert mod.date is real_date and mod.datetime is real_datetime


def test_the_env_clock_pins_an_unpinned_test(request):
    """Probe for the test below: under `CICADA_TEST_NOW` this test (which does not pin itself) sees that instant."""
    import os

    raw = os.environ.get("CICADA_TEST_NOW")
    if not raw or os.environ.get("CICADA_CLOCK_PROBE") != "1":
        pytest.skip("run by the test that sets CICADA_TEST_NOW")
    assert dt_cls.now(datetime.timezone.utc) - dt_cls.fromisoformat(raw) < datetime.timedelta(seconds=5)


@pytest.mark.parametrize("instant", ["2026-12-05T23:59:59+00:00", "2026-12-06T00:00:01+00:00", "2027-03-01T00:00:00+00:00"])
def test_the_environment_clock_sets_the_day_for_a_whole_run(instant):
    import os
    import subprocess

    env = {**os.environ, "CICADA_TEST_NOW": instant, "CICADA_CLOCK_PROBE": "1"}
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                          f"{__file__}::test_the_env_clock_pins_an_unpinned_test"], env=env, capture_output=True, text=True)
    assert out.returncode == 0 and "1 passed" in out.stdout, out.stdout[-600:]


def test_a_module_still_being_imported_on_another_thread_never_breaks_the_pin(monkeypatch):
    """Dev CI, 2026-12-11: ``dictionary changed size during iteration``, in the setup of a test that had nothing to do
    with it. A background import was adding names to its module while the pin looked through them."""
    module = types.ModuleType("still_importing")
    vars(module).update({f"name_{i}": i for i in range(50_000)}, datetime=_clock._REAL_DATETIME)   # noqa: SLF001
    monkeypatch.setitem(sys.modules, "still_importing", module)
    stop = threading.Event()

    def importing():
        n = 0
        while not stop.is_set():
            setattr(module, f"late_{n % 1000}", n)
            if n % 1000 == 999:
                for i in range(1000):
                    delattr(module, f"late_{i}")
            n += 1

    thread = threading.Thread(target=importing, daemon=True)
    every = sys.getswitchinterval()
    sys.setswitchinterval(1e-5)
    thread.start()
    try:
        for _ in range(5):
            with monkeypatch.context() as patch:
                _clock.install(patch)
                assert isinstance(module.datetime, _clock._Proxy)   # noqa: SLF001
            assert module.datetime is _clock._REAL_DATETIME          # noqa: SLF001
    finally:
        stop.set()
        thread.join()
        sys.setswitchinterval(every)
