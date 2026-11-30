#!/bin/sh
# Inside the built image: every engine found, the tests pass, Copisteria starts.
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
# The image runs as an unprivileged user, so pytest goes into /tmp, not the
# venv.  One command per line: `set -e` does not stop on a failure inside an
# `a && b` list, and that once let this script print "all checks passed"
# without running a single test.
cd /src
/opt/sheeets/bin/pip install --quiet --target /tmp/pytest "pytest>=8.0"
PYTHONPATH=/tmp/pytest /opt/sheeets/bin/python -m pytest -q -p no:cacheprovider
echo "smoke: all checks passed"
