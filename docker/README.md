# Sheeets in Docker

One image, two services: `api` (accounts, library, job queue, web interface)
and `worker` (reads queued pieces with Copisteria and Audiveris). The design is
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
| PyTorch | CPU wheels (`TORCH_INDEX=cpu`) | pip |
| LilyPond | Ubuntu 24.04's package (2.24.3; the development PC has 2.24.4; only the preview PDF uses it) | apt |

Copisteria's checkpoints are opened with `torch.load(weights_only=True)`
forced by `docker/copisteria-safe.py`, as on Windows.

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

The proxy should allow request bodies of at least 200 MB (the upload limit,
`SHEEETS_MAX_UPLOAD_MB`) and must not buffer `text/event-stream` responses
(the server sends `X-Accel-Buffering: no`).

## Data

`/data` (volume `sheeets-data`) holds `sheeets.db` and `blobs/`. Back it up;
everything else can be rebuilt. `/work` is scratch for the worker.
