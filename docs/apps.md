# The apps

Sheeets for Windows, Linux and Android: the web interface in `app/`, in a
window of its own (Tauri 2, `app/src-tauri/`). This page is for whoever
builds or releases them. The measurements behind the choices are in
`NOTES.md`, "The apps: a shell round the interface (2026-12-01)".

## What the app is, and is not

It is a thin shell. The window loads the same built files the server gives a
browser (`src/sheeets/server/web/`, from `npm run build`), and the page talks
to a Sheeets server over the public API, itself, with `fetch`. Rust opens a
link in the system's browser, gives a piece the whole screen (`fullscreen`:
an Android WebView does not give a page that, and the window has a frame only
it can drop) and updates the app.

`tauri.conf.json` has `dangerousDisableAssetCspModification` for `style-src`.
Tauri otherwise adds a nonce there for every `<style>` in `index.html`, which
cancels `'unsafe-inline'`, and the styles Verovio writes inside its drawings
are blocked: staves with no lines (0.1.2). Run `node tools/csp.mjs <built
exe>` before a release.

Not in it:

- **No reading of pages** on any device. Local processing on the desktop is
  milestone 5.
- **No macOS or iOS build**, no Windows `.msi`, no Arch package, and the
  `.deb` and `.rpm` do not enrol the machine in the Spillebulle package
  archive (Brokey's do). No sibling builds for Apple; the rest is what a
  first release could leave out.
- **Nothing native for the stand**: no keep-awake beyond what the page's own
  wake lock gets, no low-latency ink, no window size remembered.

## The copy on the device

`app/src/lib/offline/`. Every request of the interface goes through one
fetcher, and in the app that is `Local` (`local.ts`). No screen knows whether
the server answered or the device did.

| file | what it is |
|---|---|
| `shelf.ts` | the WebView's own database (IndexedDB), and one in memory for the tests. Text is kept packed |
| `local.ts` | what the server answers is kept as it passes; with no network it is answered from there. Says when the server is there again |
| `changes.ts` | what can be said with no network, and what each does to the kept answers |
| `keep.ts` | the whole look at the library: what a screen would ask for, for every piece |
| `safe.ts`, `guard.ts` | all of it once more in files of the app's own (`src-tauri/src/safe.rs`), and what the database lost put back from them |
| `localkeep.ts` | the same for `localStorage`: who is signed in and the edits not sent, written with the frame that shows them |
| `begin.ts` | what a start stands on where the database, the files or both fail |
| `link.svelte.ts` | when: at the start, when the network is back, every quarter of an hour, and 20 seconds after a change |

The rules:

- **What can wait can be sent twice.** Each change in `changes.ts` either says
  how something is to be, or makes something under an id the device chose, and
  the server takes such an id again as the same thing
  (`tests/test_server_device.py`). A request whose answer was lost is sent
  again. A new write is added there with its effect, or it needs the server.
- **While anything waits, the server is not asked how things are.** Its answer
  would lack what was said here. The queue goes first.
- **The server has the last word.** A change it refuses is set aside and named
  in Settings, and what is behind it goes. One it fails at (a 500) is tried
  five times first. Two devices that change one set list offline: the whole
  list sent last stands, as it does online.
- **A screen waits four seconds** for the server when there is a copy. The
  answer is kept when it does come.
- Engraved pages are kept in the paper's shape, which is one. With the paper
  Dynamic, they are kept in the shapes this device has shown them in, upright
  and lying; before the viewer has been opened the whole screen is guessed. An
  other shape with no network shows the nearest there is.
- Markings and the viewer's settings have their own queues (`markstore.ts`,
  `prefstore.ts`); the app keeps the first in the same database.
- Signing out empties it, and asks first if something is unsent. A token the
  server no longer takes does not: what waits is sent when somebody signs in.

Not possible with no network, because the server makes a new version of the
music: the editor, taking what a doubt offers, reading a scan, importing,
exporting. An upload made offline can be opened when it has been sent.

In a browser there is no copy: the page itself comes from the server.

`node app/tools/offline-walk.mjs <url> <token-file> <piece> <out> <a.pdf>` goes
through all of it in a browser told it is the app, and
`tools/android_offline.py` through the main part on an Android device. Run the
first after a change to a screen that writes, the second before a release.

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

## Updating

The app asks GitHub for the newest release when it starts, and again when it
is looked at after twelve hours open; Settings, About has a switch for that
and a button that asks now. A newer one is a strip at the top of the page with
Update, What is new and Not now (a week, and for that version only). It is not
drawn in the viewer, the editor or Proofread, and a download that ends while
one of them is open waits behind Install: an update closes the app. It is drawn
on the address and sign-in screens, because an app too old for its server needs
it most.

`lib/update.ts` (pure), `lib/updater.svelte.ts` and
`components/UpdateNotice.svelte` are the page's side. `src-tauri/src/update.rs`
decides what is fetched. The page gives it a version and nothing else; the
address is built there, and a version that is not newer is refused.

| installed as | what Update does |
|---|---|
| Windows setup program | fetches the setup program and runs it with a progress bar and no questions; it starts the app again |
| AppImage | fetches the new one beside the old, puts it in its place and starts it |
| AppImage in a folder that cannot be written to, `.deb`, `.rpm` | names the file and links to it. Replacing a package manager's files behind its back is undone by the next system upgrade |
| Android | fetches the APK to the app's cache (`src-tauri/android-update/`, Kotlin) and opens the system's installer. Android asks once whether Sheeets may install apps, and for a yes to every update |
| anything else | links to the release's page |

On the desktop the file has to be the size and the SHA-256 GitHub lists for it.
That says it arrived whole. It is not a signature: the Windows and Linux files
are as trustworthy as the releases page is, the same as a download by hand.
On Android the system itself refuses an update signed with another key.

`.github/workflows/android-update.yml`, run by hand, builds this commit under
an older version's name and has it update itself to the newest published
release, on an emulator, finding every button by its words
(`tools/android_update.py`). Run it after touching any of this: a broken
updater can only be repaired by hand on every device.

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
`tokens.css`, Lucide's `file-music` glyph; Android's glyph and ground apart, and the
favicon) and is checked in; run it again only if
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

Four repository secrets, set since 0.1.0.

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

The update inside the app, 2026-12-02, each time with this code built under
the number 0.1.0:

- **Windows**, on this PC: it offered the released 0.1.1, downloaded it,
  installed it and started again as 0.1.1.
- **The AppImage**, on a GitHub runner: downloaded, checked and put in the old
  file's place. Its starting again has not been seen.
- **Android**, on GitHub's emulator (Android 14, tablet): `Update test`
  (`.github/workflows/android-update.yml`), run by hand, presses its way
  through and keeps a picture of every step. Run it before a release that
  touches any of this; it signs with the release key. Read the pictures too:
  they showed the clock standing on the top bar, which no check was for. An
  emulator of Android 11 drew nothing, having a WebView from 2020.

Not run anywhere:

- **The installed `.deb`, `.rpm` and ARM64 Windows installer.** They are built
  by every release.
- A pedal on an Android device.

The owner ran 0.1.2 on a real Android tablet on 2 December 2026: it starts and
signs in, the file chooser, downloads and the pen (with pressure) work. Full
screen did not, and is rebuilt in 0.1.3.

On the Android 14 emulator, 2 and 3 December 2026: the published 0.1.2 updated
itself to the published 0.1.3 through the app. Full screen hides both system
bars on the stand, after turning and after leaving and coming back
(`tools/android_stand.py`). A piece opened and drawn on with no server, the app
killed, and the stroke sent when the server was back
(`tools/android_offline.py`).

The owner's tablet, 3 December 2026, showed a black band in full screen where
the status bar had been: the strip beside the camera, which was still kept
clear. The emulator has no camera hole unless told to, so nothing here had
shown it; `android_stand.py` now gives it one and asks for every edge of the
screen.

- The workflows were parsed and their shell steps for the version, the
  staging and the notes were run here; `actionlint` was not available.
