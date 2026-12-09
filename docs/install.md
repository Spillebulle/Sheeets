# Installing the app

The files are on the [latest release](https://github.com/Spillebulle/Sheeets/releases/latest). This page holds what
the README's Install table leaves out. How the apps are built and released is in [`apps.md`](apps.md).

## The server

The app needs a Sheeets server: it reads no scan itself. It asks for the server's address the first time it starts.
After that it keeps the whole library on the device, so every piece opens with no network, and what you change is
sent when the server can be reached again. The editor ([`editor.md`](editor.md)) and reading a scan need the server.

A server on another machine has to be reached over `https://`. Keep it at the app's version or newer: one before
0.1.3 cannot lay the engraving out for the app's screen. The server is the image in [`docker/`](../docker/README.md),
or `sheeets serve` from a checkout, and any browser can open its interface as well.

## Android

Android 7 or later. The one `.apk` also runs on 32-bit ARM. Open it and allow your browser or file manager to install
apps when asked. The app is drawn by Android System WebView, which has to be version 111 (2023) or newer; the Play
Store keeps it so on most devices.

## Windows

Windows 10 or 11. The setup program installs for you alone and asks for no Administrator. It is not signed, so
SmartScreen shows "Windows protected your PC" the first time; More info, Run anyway goes on. Windows 10 without the
WebView2 runtime gets it fetched by the installer.

## Linux

The `.deb` and `.rpm` pull in WebKitGTK 4.1, and the program they install is `sheeets-app`, so that it does not take
the name of the command line ([`command-line.md`](command-line.md)). The AppImage is one file with nothing to install.

## Updates

From 0.1.2 the app tells you when there is a newer version and updates itself; a `.deb` or `.rpm` gets the name of
the file to download.
