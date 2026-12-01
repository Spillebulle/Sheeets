# Changelog

Newest first. Each section is the release's notes, published verbatim. These
are the releases of the apps; what changed in the reading itself is in
`NOTES.md`.

## 0.1.0

- Sheeets has an app for Windows, Linux and Android. It is the same interface the server gives a browser, in a window of its own: the library, upload, review, the editor, set lists and the viewer on the stand.
- The app asks for your server's address the first time it starts and keeps it. Settings shows the address and changes it; changing it signs the device out.
- A server on another machine has to be reached over `https://`. Plain `http://` is accepted for a server on the same device only.
- The server has to be one that lets the apps in, which Sheeets does from this release on. An older server answers a browser and not the app, and the app says so.
- The app reads no page itself and keeps nothing offline yet. Every page comes from the server, so the device has to be online to open a piece; pages already opened stay turnable until the app is closed.
- Windows: a setup program for x64 and ARM64, installed for the current user without asking for Administrator. Linux: a `.deb`, an `.rpm` and an AppImage, for x86-64 and ARM64. Android: one APK for 64-bit and 32-bit ARM.
