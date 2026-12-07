"""The image's smoke test says "passed" only when its tests ran and passed.

The first smoke script printed "all checks passed" after pytest had failed to
install, and a later one read past five skipped tests in every image until
2026-12-02.  `docker/smoke_check.py` reads pytest's junit report instead of
its words, and these hold it to that.
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "docker" / "smoke_check.py"
spec = importlib.util.spec_from_file_location("smoke_check", HERE)
smoke_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke_check)
verdict = smoke_check.verdict


def report(tests=3, failures=0, errors=0, skipped=0, cases=None):
    if cases is None:
        cases = "".join(f'<testcase classname="tests.test_x" name="test_{i}" time="0.1"/>' for i in range(tests))
    return (f'<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">'
            f'<testsuite name="pytest" errors="{errors}" failures="{failures}" skipped="{skipped}" '
            f'tests="{tests}" time="1.0">{cases}</testsuite></testsuites>')


def test_a_run_whose_tests_all_passed_passes():
    ok, message = verdict(report(tests=3), 0)
    assert ok and "3 run" in message


def test_no_report_is_a_failure_whatever_the_exit_code():
    """pytest that never started (not installed, a broken import) writes nothing."""
    ok, message = verdict(None, 0)
    assert not ok and "no report" in message


def test_an_unreadable_report_is_a_failure():
    assert not verdict("", 0)[0]
    assert not verdict("<testsuites", 0)[0]


def test_a_report_with_no_tests_is_a_failure():
    ok, message = verdict(report(tests=0, cases=""), 0)
    assert not ok and "no test ran" in message


def test_a_nonzero_exit_is_a_failure_even_with_a_clean_report():
    """A worker that crashed, or an error after the report was written."""
    ok, message = verdict(report(tests=3), 1)
    assert not ok and "exited 1" in message


def test_a_failed_test_is_a_failure():
    cases = ('<testcase classname="tests.test_x" name="test_a"/>'
             '<testcase classname="tests.test_x" name="test_b"><failure message="boom"/></testcase>')
    assert not verdict(report(tests=2, failures=1, cases=cases), 1)[0]


def test_a_skipped_test_is_a_failure_and_is_named():
    cases = ('<testcase classname="tests.test_x" name="test_a"/>'
             '<testcase classname="tests.test_x" name="test_font">'
             '<skipped type="pytest.skip" message="arial.ttf not found"/></testcase>')
    ok, message = verdict(report(tests=2, skipped=1, cases=cases), 0)
    assert not ok
    assert "test_font" in message and "arial.ttf not found" in message


def test_a_single_testsuite_root_is_read_too():
    text = ('<testsuite name="pytest" errors="0" failures="0" skipped="0" tests="1">'
            '<testcase classname="tests.test_x" name="test_a"/></testsuite>')
    assert verdict(text, 0)[0]


def test_the_command_fails_when_pytest_left_no_report(tmp_path):
    """The script as sheeets-smoke calls it, on the case that once printed "passed"."""
    done = subprocess.run([sys.executable, str(HERE), str(tmp_path / "absent.xml"), "0"],
                          capture_output=True, text=True)
    assert done.returncode == 1 and "FAILED" in done.stdout
    (tmp_path / "tests.xml").write_text(report(tests=2), encoding="utf-8")
    done = subprocess.run([sys.executable, str(HERE), str(tmp_path / "tests.xml"), "0"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and "2 run, all passed" in done.stdout
