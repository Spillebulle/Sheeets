#!/bin/sh
# Inside the built image: every engine found, the tests pass, Copisteria starts.
# SHEEETS_SMOKE_WORKERS sets how many processes run the tests (default: one
# per processor the container may use; 0 runs them in pytest's own process).
set -e
echo "== engines"
sheeets engines | tee /tmp/engines.txt
for name in audiveris copisteria lilypond; do
  grep -i "$name" /tmp/engines.txt | grep -qi "yes" || { echo "MISSING: $name"; exit 1; }
done
tesseract --list-langs 2>&1 | grep -qx eng || { echo "MISSING: tesseract eng"; exit 1; }
command -v musicxml2ly > /dev/null || { echo "MISSING: musicxml2ly"; exit 1; }
echo "== web interface installed"
/opt/sheeets/bin/python -c "from sheeets.server.app import WEB; assert (WEB / 'index.html').is_file(), WEB"
echo "== copisteria --help"
copisteria --help > /dev/null
echo "== unit tests"
# pytest and pytest-xdist were installed into /opt/pytest when the image was
# built, pinned by hash (docker/test-requirements.txt); nothing is fetched now.
# The verdict is read from pytest's junit report by smoke_check.py, never from
# its words or from this script reaching its end: the first version printed
# "all checks passed" after pytest had failed to install, and one test run
# once ended with no output at all.  A run with no report, no tests, a failure
# or a skip fails.  One command per line: `set -e` does not stop on a failure
# inside an `a && b` list.
cd /src
rm -f /tmp/tests.xml
# Not `nproc`: it answers OMP_NUM_THREADS when that is set, and a run with
# OMP_NUM_THREADS=1 went to one process for twelve minutes (2026-12-07).
workers="${SHEEETS_SMOKE_WORKERS:-$(/opt/sheeets/bin/python -c 'import os; print(len(os.sched_getaffinity(0)))')}"
started=$(date +%s)
status=0
PYTHONPATH=/opt/pytest /opt/sheeets/bin/python -m pytest -q -rs -p no:cacheprovider \
  -n "$workers" --durations=10 --junitxml=/tmp/tests.xml > /tmp/tests.txt 2>&1 || status=$?
tail -n 16 /tmp/tests.txt
echo "($workers processes, $(( $(date +%s) - started )) s)"
/opt/sheeets/bin/python /src/docker/smoke_check.py /tmp/tests.xml "$status" \
  || { echo "(the whole of pytest's output follows)"; cat /tmp/tests.txt; exit 1; }
echo "smoke: all checks passed"
