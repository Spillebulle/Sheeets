# The apps

Sheeets for Windows, Linux and Android: the web interface in `app/`, in a
window of its own (Tauri 2, `app/src-tauri/`). This page is for whoever
builds or releases them. The measurements behind the choices are in
`NOTES.md`, "The apps: a shell round the interface (2026-12-01)".

## What the app is, and is not

It is a thin shell. The window loads the same built files the server gives a
browser (`src/sheeets/server/web/`, from `npm run build`), and the page talks
to a Sheeets server over the public API, itself, with `fetch`. Nothing goes
through Rust except opening a link in the system's browser.

Not in it:

- **No offline cache and no sync.** Every page comes from the server. Pages
  already fetched stay in memory until the app is closed, as in a browser
  tab; a cold start with no network shows "The server could not be reached",
  Try again and Change server. The design's milestone 3 has the cache; this
  is the shell without it.
- **No reading of pages** on any device. Local processing on the desktop is
  milestone 5.
- **No update check.** Settings, About links to the releases page.
- **No macOS or iOS build**, no Windows `.msi`, no Arch package, and the
  `.deb` and `.rpm` do not enrol the machine in the Spillebulle package
  archive (Brokey's do). No sibling builds for Apple; the rest is what a
  first release could leave out.
- **Nothing native for the stand**: no keep-awake beyond what the page's own
  wake lock gets, no low-latency ink, no window size remembered.

## Which server

In a browser the server is the one that served the page. In the app the
address is asked for on the first start (`routes/Server.svelte`), kept in the
WebView's storage under `sheeets.server`, shown and changed in Settings, and
put in front of every path by `Api` (`lib/api.ts`). All of the interface's
calls already went through `Api`: JSON, uploads, the job event stream, and
every image, SVG and download (fetched with the token and shown from a blob
address, because an `<img>` cannot send a bearer header). `lib/server.ts` is
the address logic and `lib/server.test.ts` holds it down.

- `https://` only, except for `localhost` and `127.0.0.1` (the design: plain
  HTTP is for this device). Android's release build refuses cleartext
  anyway, and that exception is not switched on.
- Changing the server signs the device out of the old one and reloads the
  page: a token belongs to the server that made it, and pictures held in
  memory are the old server's.

## The server has to let the apps in

The app's pages come from the app's own origin, so every call is
cross-origin: `http://tauri.localhost` on Windows and Android,
`tauri://localhost` on Linux. The server names those origins (and
`https://tauri.localhost`) in `server/app.py`, `APP_ORIGINS`:

- no wildcard, and no credentials: sign-in is the `Authorization` header the
  page writes, there is no cookie, so an allowed origin has nothing it holds
  no token for;
- `X-Pages` is exposed, because Review and Proofread read it;
- a preflight is cached for two hours;
- `SHEEETS_APP_ORIGINS` adds more (comma-separated; `*` is refused), for a
  development server such as `http://localhost:5173`.

**A server deployed before this change answers a browser and not the app.**
The app tells the two failures apart (`lib/server.ts`, `probe`) and says "it
does not let this app in". Deploy the server first, then hand out the app.

Tauri's HTTP plugin, which would have needed no server change, was not used:
it carries every request and response body through the app's message channel
(an upload is a 200 MB PDF at the limit, and every page of a piece is a
picture), where the WebView's own `fetch` streams both.

## Building

```console
cd app
npm ci
npm run app:build -- --bundles nsis          # Windows: target/release/bundle/nsis/
npm run app:build -- --bundles deb,rpm,appimage   # Linux
npm run app:dev                              # the shell on the Vite dev server
```

`app:dev` needs the dev server's origin allowed by the server it talks to:
`SHEEETS_APP_ORIGINS=http://localhost:5173`.

The icon is drawn by `python tools/make_icons.py` (the accent out of
`tokens.css`, Lucide's `music` glyph) and is checked in; run it again only if
the accent or the glyph changes.

Android is built only by the release workflow. `app/src-tauri/gen/` is not
kept: `tauri android init` writes the Gradle project afresh there.

## Releasing

1. One version, in `src/sheeets/__init__.py`. Copy it into `app/package.json`
   (and `npm install` for the lock file), `app/src/lib/version.ts`,
   `app/src-tauri/Cargo.toml` (and `cargo check` for its lock file), the
   links and the bold version in the README's "Download the app", and a new
   `## <version>` section at the top of `CHANGELOG.md`.
   `app/src/lib/version.test.ts` fails until they all agree.
2. Deploy the server if the release needs a newer one.
3. Push `main`, then tag `v<version>` and push the tag.
   `.github/workflows/release.yml` tests, builds and publishes; the release
   notes are the changelog section, verbatim. Running the workflow by hand
   (`workflow_dispatch`) builds everything and publishes nothing.

Files a release carries: `sheeets-setup-<v>-x64.exe`, `-arm64.exe`,
`sheeets_<v>_amd64.deb`, `_arm64.deb`, `sheeets-<v>-1.x86_64.rpm`,
`.aarch64.rpm`, `Sheeets-<v>-x86_64.AppImage`, `-aarch64.AppImage`,
`sheeets-<v>.apk`.

### Signing the APK

Four repository secrets. No sibling builds for Android, so none of them
exists anywhere yet.

| secret | what |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | the keystore file, base64 on one line |
| `ANDROID_KEYSTORE_PASSWORD` | the keystore's password |
| `ANDROID_KEY_ALIAS` | the key's alias in it |
| `ANDROID_KEY_PASSWORD` | the key's password (the same as the keystore's, for a PKCS12 keystore) |

Make the keystore once, on your own machine, and keep it and its password
somewhere that outlives this repository. Android installs an update only
over an app signed with the same key, so a lost keystore means every device
uninstalls and installs again.

```console
keytool -genkeypair -v -keystore sheeets-release.jks -storetype PKCS12 \
    -alias sheeets -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 sheeets-release.jks        # the value of ANDROID_KEYSTORE_BASE64
```

Without the secrets the workflow still builds the APK, signs it with a key
made for that run, names it `…-THROWAWAY-KEY.apk`, warns, and leaves it out
of the release: an APK signed with a different key each time cannot be
installed over the one before.

The Windows setup program is not signed. SmartScreen warns on first run.

## What has been run, and what has not

Run on this PC, 2026-12-01 (Windows 11, WebView2), against a scratch server
started from this branch: the NSIS installer built, installed silently for
the current user and uninstalled again; the app started; the address screen;
each of its refusals; setup; an upload and its job row; Settings; the link to
the system's browser (and a `file:` address refused); the address and the
token kept across a restart; Change server signing the device out. Against
`https://sheeets.blarrowtv.com`, which did not yet have the change above, the
app said the server does not let it in, which is right.

Not run anywhere:

- **Every Linux bundle and the ARM64 Windows installer.** Their build steps
  are Brokey's (runners, packages, AppImage) with Tauri's bundler making the
  `.deb` and `.rpm` where Brokey has its own scripts.
- **The whole Android job**: the SDK and NDK the runner carries, `tauri
  android init --ci`, the path of the unsigned APK, `zipalign` and
  `apksigner`. And on a device: that the WebView at `http://tauri.localhost`
  reaches an `https://` server, the file chooser for an upload, downloads
  (the interface saves a file through a blob link, which an Android WebView
  may not act on), the pen, the pedal, full screen.
- **The CI workflow.** Its Python job is the first time the suite runs on a
  bare Ubuntu runner and not in the image.
- The workflows were parsed and their shell steps for the version, the
  staging and the notes were run here; `actionlint` was not available.
