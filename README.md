<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/images/banner-paper.png">
    <img src="docs/images/banner.png" alt="Sheeets" width="800">
  </picture>
</p>

<p align="center">Turn a scan of sheet music into a file you can edit, and <b>be told which bars to check</b>.</p>

![The Sheeets editor: a two-stave piano piece on the page, the tools above it and the note palette below](docs/images/window.png)

## Download

**Sheeets 0.7.16** · [All files and checksums](https://github.com/Spillebulle/Sheeets/releases/latest)

| System | x86-64 | ARM64 |
|---|---|---|
| Windows | [Installer](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets-setup-0.7.16-x64.exe) | [Installer](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets-setup-0.7.16-arm64.exe) |
| Debian, Ubuntu, Mint | [`.deb`](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets_0.7.16_amd64.deb) | [`.deb`](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets_0.7.16_arm64.deb) |
| Fedora, openSUSE | [`.rpm`](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets-0.7.16-1.x86_64.rpm) | [`.rpm`](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets-0.7.16-1.aarch64.rpm) |
| Any other Linux | [AppImage](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/Sheeets-0.7.16-x86_64.AppImage) | [AppImage](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/Sheeets-0.7.16-aarch64.AppImage) |
| Android | | [`.apk`](https://github.com/Spillebulle/Sheeets/releases/download/v0.7.16/sheeets-0.7.16.apk) |

## Install

| System | After downloading |
|---|---|
| Ubuntu, Debian, Mint | `sudo apt install ./sheeets_0.7.16_amd64.deb` |
| Fedora, openSUSE | `sudo dnf install ./sheeets-0.7.16-1.x86_64.rpm` |
| Any other Linux | `chmod +x Sheeets-0.7.16-x86_64.AppImage`, then open it |
| Windows | Open the installer |
| Android | Open the `.apk` and allow the install when asked |
| The server | Build the image and start it as [`docker/README.md`](docker/README.md) says |

The app reads no scan itself: it asks for a Sheeets server's address when it first starts, and keeps the whole library
on the device after that. What each system needs, and the updates: [`docs/install.md`](docs/install.md).

## Reading a scan

Any image or PDF in, the whole of its music out as MusicXML, which MuseScore, Sibelius, Dorico and Finale all open.
Nothing musical is changed on a guess: every reason to distrust a bar is listed beside the file, with the page it came
from and the alternatives. How it decides, and how accurate it is: [`docs/command-line.md`](docs/command-line.md).

## Doubts

Each doubt shows the bar on the scan beside the reading, says in words what is in question, and is answered by
choosing the bar that is right. Choosing a version writes it into a new version of the file; the one before is kept.

## Library

<img src="docs/images/library.png" alt="The Library: six pieces, each with Open, Review and Edit" align="right" width="300">

Every piece on the server: upload a scan, write a new piece, or import a notation file. Search by title, composer,
instrument or file name, and sort by title, composer or instrument.

<br clear="right">

## The stand

<img src="docs/images/viewer.png" alt="A six-part march open full screen in the viewer, ready to turn" align="right" width="300">

A piece full screen for playing from, turned by a tap, a swipe or a Bluetooth pedal. Write on the page with a pen,
highlighter, text or stamps, and play through a set list with a card between pieces. How: [`docs/viewer.md`](docs/viewer.md).

<br clear="right">

## The editor

Notes, rests, signs, texts and whole passages, written and corrected on the same page the stand shows. Save makes a new
version and keeps the one before; markings follow their bars. Every key and tool: [`docs/editor.md`](docs/editor.md).

## Listening

Playback with recordings of real instruments, ninety percussion instruments among them, and the pages follow the
music. Every recording's source is in the credits below.

## Without a network

The app keeps the whole library on the device, so every piece opens with no network. What you change is sent when the
server can be reached again.

## On the command line

| Command | Does |
|---|---|
| `sheeets transcribe scan.pdf -o piece.musicxml` | the whole page as MusicXML, with its doubts and a preview PDF |
| `sheeets extract score.pdf --part bottom -o part.pdf` | one staff cut out of a score and laid out as a part |
| `sheeets retype score.pdf --part bottom -o fresh.pdf` | that part read again and engraved fresh |
| `sheeets parts book.pdf --split parts/` | a book holding every part split into one PDF per player |

Installing it and the engines, and every option: [`docs/command-line.md`](docs/command-line.md).

## Credits

| What | By | Licence |
|---|---|---|
| [Archivo](https://github.com/Omnibus-Type/Archivo), the typeface | Omnibus-Type | SIL Open Font License 1.1 |
| [Lucide](https://lucide.dev), the icons | Lucide Contributors | ISC |
| [Bravura](https://github.com/steinbergmedia/bravura), the music glyphs of the stamps | Steinberg Media Technologies | SIL Open Font License 1.1 |
| [Verovio](https://www.verovio.org), the engraving | RISM Digital Center and contributors | LGPL-3.0 |
| [Versilian Community Sample Library](https://github.com/sgossner/VCSL) | Versilian Studios | CC0 1.0 |
| [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) | Versilian Studios | CC0 1.0 |
| [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums) | Versilian Studios and Karoryfer Samples | CC0 1.0 |
| [Big Rusty Drums](https://github.com/sfzinstruments/karoryfer.big-rusty-drums) | Karoryfer Samples | CC0 1.0 |
| [Swirly Drums](https://github.com/sfzinstruments/karoryfer.swirly-drums) | Karoryfer Samples | CC0 1.0 |
| [FreePats World Percussion](https://github.com/freepats/world-percussion) | Xavimart, Gonzalo and Roberto | CC0 1.0 |
| [Body Percussion](https://github.com/sfzinstruments/body_percussion) | sfzinstruments | CC0 1.0 |
| [Ethan's Original SoundFonts](https://ethanwiner.com/ewsf2.html) | Ethan Winer | free for any use |
| [jSteelDrum](https://github.com/sfzinstruments/jlearman.SteelDrum) | Jeff Learman | Unlicense |
| [A Sampled Celesta](https://gitlab.com/Nbickford/a-sampled-celesta), in [whole tones in mono](https://github.com/Digital-Defiance/copyist-celesta) | Neil Bickford; Digital Defiance | CC0 1.0 |
| [Spanish Classical Guitar](https://github.com/freepats/spanish-classical-guitar), [Button Accordion HN](https://github.com/freepats/button-accordion-HN) | FreePats | CC0 1.0 |
| [Bear Sax](https://github.com/sfzinstruments/karoryfer.bear-sax), [Weresax](https://github.com/sfzinstruments/karoryfer.weresax), [Big Cat Cello](https://github.com/sfzinstruments/karoryfer-bigcat.cello) | Karoryfer Samples (the cello with bigcat) | CC0 1.0 |
| [Musical Instrument Samples](https://theremin.music.uiowa.edu/MIS.html) | University of Iowa Electronic Music Studios | free for any use |
| [Single recordings on Freesound](https://freesound.org) | cmorris035, jfmcrae, Solar01, cabled_mess and spt3125 | CC0 1.0 |
| [The wind machine](https://freesound.org/people/YleArkisto/sounds/455592/), shortened and evened out | YleArkisto (Yleisradio) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

`tools/make_sounds.py` fetches each recording from its pinned source and cuts it to size.

## Licence

GNU General Public License v3.0 or later. See [LICENSE](LICENSE).
