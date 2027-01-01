# Sheeets in Docker

One image, two services: `api` (accounts, library, job queue, web interface)
and `worker` (reads queued pieces with
Copisteria, twice; Audiveris reads them too where a reading is asked to be more
thorough, or Copisteria cannot read the piece). The design is
`docs/superpowers/specs/2026-11-10-apps-design.md`.

## Build

From the repository root (the build context must be the root; `.dockerignore`
keeps `fleet/`, `work/` and every PDF out, so no score can end up in the image):

```console
(cd app && npm ci && npm run build)   # on a machine with AVX2; not inside the image
docker build -f docker/Dockerfile -t sheeets:latest .
docker run --rm sheeets:latest sheeets-smoke     # engines found, tests pass
```

What is fetched, and how it is pinned:

| what | pinned to | checked |
|---|---|---|
| Audiveris | release 5.6.2, `ubuntu24.04-x86_64.deb` (the version the baseline was measured on) | sha256 from the release |
| tesseract legacy `eng.traineddata` | `tesseract-ocr/tessdata` commit `ced7875` | sha256, identical to the file used on the development PC |
| Copisteria | `kobimusic/copisteria` commit `c685f28` | git commit |
| Copisteria weights | Hugging Face `kobimusic/copista-28m` revision `44464d1` (model card: Apache-2.0) | sha256 of each `.pt`, identical to the development PC |
| Copisteria's small detector | Hugging Face `kobimusic/copista-2m` revision `c37d89e` (the second reading, `--detector 2m`) | sha256, identical to the development PC |
| Sheeets' own Python packages | `docker/constraints.txt`, what the live server ran on 2026-12-04 | pip; a new `opentelemetry-api` broke FastAPI the day it came out, and the smoke test stopped the deploy |
| PyTorch | CPU wheels (`TORCH_INDEX=cpu`); the GPU image pins `torch==2.15.0` from `cu132` | pip |
| LilyPond | Ubuntu 24.04's package (2.24.3; the development PC has 2.24.4; only the preview PDF uses it) | apt |

Copisteria's checkpoints are opened with `torch.load(weights_only=True)`
forced by `docker/copisteria-safe.py`, as on Windows.

| what | pinned to | checked |
|---|---|---|
| setuptools (builds Sheeets' own package) | `docker/build-requirements.txt` | sha256 (`--require-hashes`) |
| pytest, pytest-xdist and what they need (the smoke test) | `docker/test-requirements.txt`, installed into `/opt/pytest` at build time | sha256 (`--require-hashes`) |

## Testing the image, and keeping a code change fast

The layers are ordered so that a change to Sheeets' code rebuilds in 85-100 s
on pancake, not 260-290 s: the engines, then Sheeets' Python
packages (read from `pyproject.toml`, held to `constraints.txt`; rebuilt only
when either changes), then pytest, and Sheeets' own code last, installed with
`--no-deps` and checked with `pip check`.

`sheeets-smoke` runs the whole suite with pytest-xdist, one process per
processor the container is given (`SHEEETS_SMOKE_WORKERS` to choose; 0 for
one process). Its verdict is read from pytest's junit report by
`smoke_check.py`, which fails a run with no report, no tests, a failure or a
skip; `tests/test_smoke_check.py` holds it to that. `python tools/release.py`
does build, smoke test, deploy and the beta APK in one command, each step
timed (`--tag sheeets:fasttest` builds and tests without deploying). Figures:
`NOTES.md`, "The developer's loop".

## Run

```console
docker compose -f docker/compose.yaml up -d api
docker compose -f docker/compose.yaml exec api sheeets add-worker --data /data --label pancake
# put the printed token in SHEEETS_WORKER_TOKEN (a .env file beside compose.yaml), then
docker compose -f docker/compose.yaml up -d worker
```

Until the account exists, creating it needs the **setup code** the `api`
service prints at start (`docker compose logs api`: "No account yet. Setup
code: …"), so whoever reaches a new server first cannot claim it. Open the
web interface, enter the code, create the account, upload a scan.

**HTTPS** comes from the proxy in front: Nginx Proxy Manager, set up through
HomeLab Manager, which also makes the DNS record and the Let's Encrypt
certificate. NPM runs on the host network, so `api` publishes one high port
on the host (`38431:8080`) and NPM forwards to `192.168.0.4:38431`. Plain HTTP
only travels between the proxy and the container. Keep that port closed at
the router: only the proxy should reach it.

Sign-in is rate limited per client address and overall. The client address is
taken from `X-Forwarded-For` only when the request comes from
`SHEEETS_TRUSTED_PROXIES` (`*` is refused), so a client cannot pick its own
address. The compose network has a fixed subnet (`172.30.0.0/24`), so a
request NPM forwards to the published port arrives from the gateway
`172.30.0.1`. That address and the host's own are the trusted ones.

The desktop and Android apps (`docs/apps.md`) call the server from their own
origin, which the server allows by name: `http://tauri.localhost`,
`https://tauri.localhost` and `tauri://localhost`, without credentials.
`SHEEETS_APP_ORIGINS` adds more, comma-separated (`*` is refused); nothing
needs setting for the released apps. A server built before 2026-12-01 does
not send those headers, and the apps say it does not let them in.

The proxy should allow request bodies of at least 200 MB (the upload limit,
`SHEEETS_MAX_UPLOAD_MB`) and must not buffer `text/event-stream` responses
(the server sends `X-Accel-Buffering: no`).

## A GPU worker

A second worker on `lin-fridge-01` (RTX 2070), from the same Dockerfile built
with CUDA wheels. It has no API: it claims jobs from the server over HTTPS.
There is no Docker on the development PC, so `docker/remote.py` builds through
Portainer (environment 6 is fridge, 2 is pancake; the token is read from
`~/.secrets/homelab.env`):

```console
export MSYS_NO_PATHCONV=1      # Git Bash only: keeps /opt/... a Linux path
python docker/remote.py build 6 sheeets:gpu TORCH_INDEX=cu132 \
    "TORCH_PACKAGES=torch==2.15.0 torchvision==0.29.2" \
    APT_MIRROR=http://mirrors.edge.kernel.org/ubuntu
python docker/remote.py run 6 sheeets:gpu --gpu -- sheeets-smoke
```

`APT_MIRROR` is there because fridge cannot reach Canonical's package servers.
`tools/release.py` does this after it deploys pancake (`--no-gpu` leaves the
worker as it is), and retries the build once if Portainer's stream drops.
The stack is `docker/compose.gpu.yaml` (Portainer stack `sheeets-gpu`), with
its own token from `sheeets add-worker --label fridge-gpu` on the server.

Where Copisteria runs is set by `COPISTERIA_DEVICE` (`cpu`, the default, or
`cuda`), read by `copisteria-safe.py`. On a GPU it is held to float32
(`COPISTERIA_PRECISION`); its own bfloat16 is no faster and reads about one
note in seventy differently. Even in float32 a GPU reading differs from a CPU
reading by a bar in a few hundred. Figures: `NOTES.md`, "Copisteria on a GPU".

**The card's files are named in the compose file (`devices:`), and have to
stay there.** With the reservation alone the running container loses the card
the next time systemd reloads on the host, which Ubuntu's automatic updates do
several times a week (`NOTES.md`, "The card that went away"). Portainer keeps
its own copy of the stack's file and a release sends that one back, so a change
to `compose.gpu.yaml` reaches the server only by changing the stack; the
release checks that the worker has its card and that the files are named.

A worker with `COPISTERIA_DEVICE=cuda` reads on the card or not at all. It asks
for the card when it starts, every minute, and before each piece and page.
Where it is gone, the worker gives the piece back to the queue, tells the
server and stops with exit status 75; `restart: unless-stopped` starts it
again, and a restarted container has its card. Meanwhile the app shows "No
graphics card" at the top, `/api/health` has `"card": "missing"` (`"silent"`
when that worker has not been heard from for ten minutes), and
`/api/health/card` answers 503, for a monitor. A page the card fails on twice
while it is there is still read on the processor, and the version's warnings
name it.

On the development PC the same switch is `SHEEETS_COPISTERIA=copisteria-gpu`
(a second environment with CUDA wheels, RTX 3080); plain `copisteria` stays
on the CPU so that the benchmarks' cached readings stay comparable.

## Old images

A build takes the name from the image before it. A release removes those
images, on both servers, after its checks have passed; only the running image
and the one for `--rollback` stay. By hand:

```console
python docker/remote.py tidy 2 --look     # which unnamed Sheeets images nothing uses
python docker/remote.py tidy 2            # take them away
```

`tools/leftovers.py` says which those are. Do not use `docker image prune` or
`docker volume prune` on a server that other programs share.

## Data

`/data` (volume `sheeets-data`) holds `sheeets.db` and `blobs/`. Back it up;
everything else can be rebuilt. `/work` is scratch for the worker.

`/data/builtin-sounds/` holds the app's own sounds, one lossless FLAC file
each, named by its sha256 (1-2 GB; at most `SHEEETS_BUILTIN_SOUNDS_GB`, 5 by
default). The app carries none of them: a device fetches a sound from here
the first time it is played and keeps it, and the offline copy fetches those
its pieces use. They are made on a PC and sent, never built into the image:

```console
python tools/make_sounds.py <cache> --out <folder>          # the FLAC files and app/src/lib/sounds.json
sheeets sounds-upload <folder> --server https://<the server> --name <account>
```

`sounds-upload` checks every file against the index first, sends only what
the server lacks (8 MB pieces, resumed where a run stopped), and signs out
again; the password comes from `SHEEETS_PASSWORD` or is asked. Send the set
before deploying a web build whose `sounds.json` names it, or the new build
plays stand-ins until it arrives. Old sounds stay (a device on an older app
may still ask for them); a device lets go of those its app no longer names.
The folder can be rebuilt from the sources, so it need not be backed up.

Back up the whole volume, not only the database file: a SQLite file copied
while the server writes it can come back torn. So `sheeets serve` writes a
consistent copy (SQLite's backup routine, integrity checked) into
`/data/snapshots/auto-<time>.db` at start and every
`SHEEETS_SNAPSHOT_HOURS` hours (6 by default, 0 for none; the newest eight
are kept), and `tools/release.py` writes `release-<time>-<old>-to-<new>.db`
before it deploys (ten kept). A blob is written whole under a temporary name
and renamed, so copying `blobs/` at any moment is safe.

To put a snapshot back: stop the stack, copy the snapshot over
`/data/sheeets.db`, delete `sheeets.db-wal` and `sheeets.db-shm`, start it.
Everything done since the snapshot is lost. Blobs added since stay, unused.
A piece deleted since comes back without its files (a delete removes them at
once): take those from the nightly backup of the volume.
