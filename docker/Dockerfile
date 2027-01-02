# Sheeets: one image, two commands.
#   sheeets serve  --data /data                              (the API and web UI)
#   sheeets worker --server http://api:8080 --workdir /work  (reads pieces)
#
# Built from the repository root, after `cd app && npm run build`:
#   docker build -f docker/Dockerfile -t sheeets .
# No score is ever copied in: .dockerignore keeps fleet/, work/ and every PDF out.
# Everything fetched is pinned and checked by hash; see docker/README.md.

# The web UI is built before the image (`npm run build` in app/, which writes
# src/sheeets/server/web/) and copied in with the Python package.  It is not
# built in here: lin-pancake-01's Xeon E5-2450 has AVX but not AVX2, and the
# bundler's native code dies on it with "Illegal instruction" (measured).

# --------------------------------------------------------------- runtime
FROM ubuntu:24.04

ARG AUDIVERIS_VERSION=5.6.2
ARG AUDIVERIS_SHA256=9fad0c1ec181990aaa9bfe7dd0145ef38efc05a6ed9b03248dc6ecb38fefc682
ARG TESSDATA_COMMIT=ced78752cc61322fb554c280d13360b35b8684e4
ARG TESSDATA_SHA256=daa0c97d651c19fba3b25e81317cd697e9908c8208090c94c3905381c23fc047
ARG COPISTERIA_COMMIT=c685f280914d91a694494588d9f6a376d7917eba
ARG COPISTA_REVISION=44464d11234a22ba23634ec8eb1e31e3b012021a
ARG COPISTA_2M_REVISION=c37d89e1e52edc95c1a73bda0aea5f2f71a9c763
# cpu, or a CUDA wheel index name for the GPU worker (docker/README.md, "A GPU
# worker"), and the packages to take from it, so a version can be pinned.
ARG TORCH_INDEX=cpu
ARG TORCH_PACKAGES="torch torchvision"
# Empty for Ubuntu's own servers, or a mirror's URL ending in /ubuntu.
ARG APT_MIRROR=

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    SHEEETS_AUDIVERIS=/opt/audiveris/bin/Audiveris \
    TESSDATA_PREFIX=/opt/tessdata \
    SHEEETS_DATA=/data

# An Ubuntu mirror, for a host that cannot reach Canonical's own servers.
# From a container on lin-fridge-01, archive.ubuntu.com and
# security.ubuntu.com answer on neither port 80 nor 443 while other mirrors
# do (measured 2026-11-30).  apt checks the archive's signature whatever
# server the lists came from.
RUN if [ -n "${APT_MIRROR}" ]; then \
        sed -i "s|http://archive.ubuntu.com/ubuntu|${APT_MIRROR}|g; s|http://security.ubuntu.com/ubuntu|${APT_MIRROR}|g" \
            /etc/apt/sources.list.d/ubuntu.sources; \
    fi

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip ca-certificates curl git \
        tesseract-ocr lilypond fontconfig fonts-dejavu-core ffmpeg \
        libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Audiveris, the pinned release (CLAUDE.md: the baseline was measured on it).
# Its post-install script does two things only, `xdg-desktop-menu install` and
# `xdg-mime install`, and on a bare image each fails with exit 3 ("No writable
# system menu/mimetype directory found"), so the directories they look for
# are made first.
RUN mkdir -p /etc/xdg/menus/applications-merged /usr/share/applications \
        /usr/share/desktop-directories /usr/share/mime/packages \
    && curl -fsSL -o /tmp/audiveris.deb \
        "https://github.com/Audiveris/audiveris/releases/download/${AUDIVERIS_VERSION}/Audiveris-${AUDIVERIS_VERSION}-ubuntu24.04-x86_64.deb" \
    && echo "${AUDIVERIS_SHA256}  /tmp/audiveris.deb" | sha256sum -c - \
    && apt-get update && apt-get install -y --no-install-recommends /tmp/audiveris.deb \
    && rm -rf /tmp/audiveris.deb /var/lib/apt/lists/* \
    && test -x "${SHEEETS_AUDIVERIS}"

# The legacy English model Audiveris needs (Ubuntu ships the LSTM-only one).
RUN mkdir -p /opt/tessdata \
    && curl -fsSL -o /opt/tessdata/eng.traineddata \
        "https://raw.githubusercontent.com/tesseract-ocr/tessdata/${TESSDATA_COMMIT}/eng.traineddata" \
    && echo "${TESSDATA_SHA256}  /opt/tessdata/eng.traineddata" | sha256sum -c -

# Copisteria in its own environment, at the commit that was measured, with
# its weights from the published models at fixed revisions, checked by hash.
# Both detectors: until 2026-11-30 only copista-28m's was fetched, so every
# second reading (`--detector 2m`, two_engines.read_again) failed in the image
# and the deployed worker said only "copisteria was not read again".
RUN git clone https://github.com/kobimusic/copisteria /opt/copisteria \
    && git -C /opt/copisteria checkout "${COPISTERIA_COMMIT}" \
    && python3 -m venv /opt/copisteria/.venv \
    && /opt/copisteria/.venv/bin/pip install --no-cache-dir \
        --index-url "https://download.pytorch.org/whl/${TORCH_INDEX}" ${TORCH_PACKAGES} \
    && /opt/copisteria/.venv/bin/pip install --no-cache-dir -e /opt/copisteria \
    && /opt/copisteria/.venv/bin/pip install --no-cache-dir "huggingface_hub>=0.24" \
    && /opt/copisteria/.venv/bin/hf download kobimusic/copista-28m \
        --revision "${COPISTA_REVISION}" --include "*.pt" --local-dir /opt/copisteria/models \
    && /opt/copisteria/.venv/bin/hf download kobimusic/copista-2m \
        --revision "${COPISTA_2M_REVISION}" --include "small/*.pt" --local-dir /opt/copisteria/models \
    && cd /opt/copisteria/models \
    && printf '%s  %s\n' \
        7a3eb0362b44016e941680c5df1e133239576592ab134057c3dbac8e9f3b8838 evidence-2m.pt \
        9f1db282271fb1064461387da4a2e15de14b099c49b619c21429cdc45be85cfe small/v7_obj-recall-30m_best.pt \
        b6dd1d9e0431e267f088ab5a2201c102920cd3da806f77950c9df6217aeb76e4 small/v7_obj-recall_best.pt \
       | sha256sum -c - \
    && rm -rf /opt/copisteria/models/.cache
COPY docker/copisteria-safe.py /opt/copisteria-safe.py
COPY src/sheeets/recognize/one_staff.py src/sheeets/recognize/bar_ends.py /opt/
COPY docker/copisteria /usr/local/bin/copisteria
# The checkout may have Windows line endings, and a "#!/bin/sh" line ending
# in CR fails with "no such file or directory" (measured 2026-11-11), so
# scripts are normalised to LF here.
RUN sed -i 's/\r$//' /usr/local/bin/copisteria /opt/copisteria-safe.py \
    && chmod +x /usr/local/bin/copisteria

# Sheeets' Python packages before Sheeets itself, so that a change to the code
# rebuilds in seconds: this layer is rebuilt only when pyproject.toml or the
# constraints change.  The list is read from pyproject.toml (its dependencies
# and the `server` extra), so it cannot drift from the package's own; until
# 2026-12-07 every code change installed numpy, scipy, Verovio and PyMuPDF
# again.  setuptools is pinned by hash and the package is then built without
# fetching a fresh, unpinned one each time.
COPY pyproject.toml docker/constraints.txt docker/build-requirements.txt /src/
RUN python3 -m venv /opt/sheeets \
    && /opt/sheeets/bin/pip install --no-cache-dir --require-hashes -r /src/build-requirements.txt \
    && python3 -c "import tomllib; p = tomllib.load(open('/src/pyproject.toml', 'rb'))['project']; print('\n'.join(p['dependencies'] + p['optional-dependencies']['server']))" > /src/requirements.txt \
    && /opt/sheeets/bin/pip install --no-cache-dir -c /src/constraints.txt -r /src/requirements.txt
# What sheeets-smoke runs the tests with, pinned by hash, beside the venv.
COPY docker/test-requirements.txt /src/test-requirements.txt
RUN /opt/sheeets/bin/pip install --no-cache-dir --require-hashes --target /opt/pytest -r /src/test-requirements.txt

# Sheeets itself, with the web UI built above.  --no-deps: everything it needs
# is above, and `pip check` fails the build if anything is not.
COPY README.md LICENSE /src/
COPY src/ /src/src/
RUN test -f /src/src/sheeets/server/web/index.html     || { echo "build the web UI first: cd app && npm run build"; exit 1; }
RUN /opt/sheeets/bin/pip install --no-cache-dir --no-deps --no-build-isolation /src \
    && /opt/sheeets/bin/pip check \
    && ln -s /opt/sheeets/bin/sheeets /usr/local/bin/sheeets \
    && /opt/sheeets/bin/python -c "from sheeets.server.app import WEB; assert (WEB / 'index.html').is_file(), WEB"
COPY tests/ /src/tests/
# Tests hold the app's viewer settings, instruments and sounds against the server's.
COPY app/src/lib/prefs.ts app/src/lib/instruments.json app/src/lib/sounds.json app/src/lib/marks.ts app/src/lib/viewer.ts app/src/lib/stamps.ts app/src/lib/gmdrums.json app/src/lib/spelling.json /src/app/src/lib/
COPY app/src/desk/ /src/app/src/desk/
# Whole: a test that reads a tool the image had not was three failed builds.
COPY tools/ /src/tools/
# The smoke test's verdict is read from pytest's report by smoke_check.py,
# which tests/test_smoke_check.py holds to that (it looks for it here).
COPY docker/smoke_check.py /src/docker/smoke_check.py
COPY docker/smoke.sh /usr/local/bin/sheeets-smoke
RUN sed -i 's/\r$//' /usr/local/bin/sheeets-smoke && chmod +x /usr/local/bin/sheeets-smoke

# ubuntu:24.04 ships a user "ubuntu" with uid 1000; it goes first.
RUN userdel --remove ubuntu \
    && useradd --create-home --uid 1000 sheeets && mkdir -p /data /work \
    && chown sheeets:sheeets /data /work
USER sheeets
WORKDIR /home/sheeets
VOLUME ["/data", "/work"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD curl -fsS http://localhost:8080/api/health || exit 1
CMD ["sheeets", "serve", "--data", "/data", "--port", "8080"]
