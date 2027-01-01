"""Command line.

    sheeets inspect score.pdf --pages 3-               # what is on the pages
    sheeets inspect score.pdf --pages 3 --overlay out/ # numbered staves, to look at
    sheeets extract score.pdf --part bottom --pages 3- -o percussion.pdf
    sheeets retype  score.pdf --part bottom --pages 3- -o fresh.pdf
    sheeets engines                                    # what can read music here
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .paper import PAGE_SIZES_MM, PageSetup
from .pipeline import analyse, extract_part
from .retype import retype


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sheeets", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=f"sheeets {__version__}")
    subs = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("score", help="a PDF, an image, or a folder of images")
    common.add_argument("--pages", default=None,
                        help="which pages, 1-based: '3-', '3-8', '1,4,7-9' (default: all)")
    common.add_argument("--dpi", default="auto",
                        help="render resolution; 'auto' reads it off the scan (min 300)")

    ins = subs.add_parser("inspect", parents=[common],
                          help="report the staves found on each page")
    ins.add_argument("--overlay", metavar="DIR",
                     help="write each page with its staves numbered, to identify a part")
    ins.add_argument("--labels", metavar="DIR",
                     help="write the label column beside each staff as its own image")

    ext = subs.add_parser("extract", parents=[common], help="write one part out")
    ext.add_argument("--part", default="bottom",
                     help="bottom | top | all | index (-1, 17) | range (17..18) | name:Perc")
    ext.add_argument("-o", "--out", required=True,
                     help="output.pdf, geometry.json, or a folder for PNGs")
    ext.add_argument("--name", default="", help="what to call the part in the output")
    ext.add_argument("--title", default="", help="heading on the first page")
    ext.add_argument("--staff-mm", type=float, default=1.75,
                     help="staff space on paper; 1.75 is a normal engraved part")
    ext.add_argument("--page", default="a4", choices=sorted(PAGE_SIZES_MM),
                     help="output paper size")
    ext.add_argument("--landscape", action="store_true")
    ext.add_argument("--margin-mm", type=float, default=14.0)
    ext.add_argument("--gap-mm", type=float, default=5.0)
    ext.add_argument("--pad", type=float, default=3.5, metavar="SPACES",
                     help="how much room above and below the staff to keep")
    ext.add_argument("--labels", default="first", choices=["first", "all", "none"],
                     help="keep the instrument label from the score (default: first only)")
    ext.add_argument("--show-sources", action="store_true",
                     help="print the source page number beside each system")
    ext.add_argument("--quiet", action="store_true")

    ret = subs.add_parser("retype", parents=[common],
                          help="read the part with an OMR engine and set it again, fresh")
    ret.add_argument("--part", default="bottom", help="which staff, as for extract")
    ret.add_argument("-o", "--out", required=True, help="the freshly engraved PDF")
    ret.add_argument("--engine", default=None,
                     help="oemer | audiveris | external (default: the first installed)")
    ret.add_argument("--name", default="", help="what to call the part")
    ret.add_argument("--title", default="", help="heading on the first page")
    ret.add_argument("--staff-size", type=float, default=20.0,
                     help="LilyPond staff size for the fresh engraving")
    ret.add_argument("--page", default="a4", choices=sorted(PAGE_SIZES_MM))
    ret.add_argument("--landscape", action="store_true")
    ret.add_argument("--omr-dpi", type=float, default=400.0,
                     help="resolution the engine is fed at")
    ret.add_argument("--omr-staff-mm", type=float, default=2.2,
                     help="staff size of the draft the engine reads")
    ret.add_argument("--workdir", default=None,
                     help="keep the draft, page images and per-page MusicXML here")
    ret.add_argument("--read-from", default="score", choices=["score", "part"],
                     help="give the engine the original score pages (default) or the "
                          "extracted part; the score reads better, see NOTES.md")
    ret.add_argument("--jobs", type=int, default=1, metavar="N",
                     help="recognise N pages at a time (the engines are subprocesses)")
    ret.add_argument("--reuse", action="store_true",
                     help="keep the MusicXML already in --workdir instead of reading again")
    ret.add_argument("--proof", metavar="FILE.pdf",
                     help="the scan of every page whose bars were flagged, to correct from")
    ret.add_argument("--report", metavar="FILE.json",
                     help="write the proofreading report (page by page) as JSON")
    ret.add_argument("--quiet", action="store_true")

    tr = subs.add_parser("transcribe", parents=[common],
                         help="read the whole score and write it as MusicXML, with "
                              "a list of the bars to check")
    tr.add_argument("-o", "--out", required=True, help="the MusicXML to write")
    tr.add_argument("--engine", default=None,
                    help="copisteria | audiveris | oemer | external.  Default: copisteria "
                         "reads the page twice, and audiveris steps in where it cannot, when "
                         "both are installed; otherwise the first installed")
    tr.add_argument("--readings", default="3",
                    help="how many times to read each page, prepared differently, "
                         "and compare (default 3; 1 is three times faster and "
                         "cannot see a wrong note; 5 is for small print on a poor "
                         "scan).  Or the preparations by name: "
                         "plain,levels-fit30 — see sheeets.render")
    tr.add_argument("--thorough", action="store_true",
                    help="let audiveris read every page as well and list where it differs: "
                         "about three times as long, more wrong bars found in scanned piano "
                         "music and many more right ones listed")
    tr.add_argument("--title", default="", help="title to put in the file")
    tr.add_argument("--workdir", default=None,
                    help="keep the page images and per-page MusicXML here")
    tr.add_argument("--reuse", action="store_true",
                    help="keep recognition already in --workdir instead of reading again")
    tr.add_argument("--jobs", type=int, default=1, metavar="N",
                    help="recognise N pages at a time")
    tr.add_argument("--no-preview", action="store_true",
                    help="do not engrave a PDF to put beside the scan")
    tr.add_argument("--quiet", action="store_true")

    bk = subs.add_parser("parts", parents=[common],
                         help="find which pages hold which player, in a book of parts")
    bk.add_argument("--split", metavar="DIR",
                    help="also write one PDF per player into this folder")
    bk.add_argument("--manifest", metavar="FILE.json",
                    help="write the parts as fleet cases")

    subs.add_parser("engines", help="list the OMR engines and the engraver found here")

    srv = subs.add_parser("serve", help="run the Sheeets server (API and web interface)")
    srv.add_argument("--data", default=None, help="data folder (default: $SHEEETS_DATA)")
    srv.add_argument("--host", default="0.0.0.0")
    srv.add_argument("--port", type=int, default=8080)

    aw = subs.add_parser("add-worker", help="make a token for a worker; prints it once")
    aw.add_argument("--data", default=None, help="the server's data folder")
    aw.add_argument("--label", required=True, help="a name for the worker, e.g. fridge")

    wk = subs.add_parser("worker", help="read queued pieces for a Sheeets server")
    wk.add_argument("--server", required=True, help="the server's address, e.g. http://api:8080")
    wk.add_argument("--token", default=None, help="worker token (default: $SHEEETS_WORKER_TOKEN)")
    wk.add_argument("--workdir", default="sheeets-work")
    wk.add_argument("--jobs", type=int, default=3, help="pages read at once")
    wk.add_argument("--once", action="store_true", help="read at most one piece, then stop")

    su = subs.add_parser("sounds-upload", help="send the app's own sounds (tools/make_sounds.py's FLAC files) to a server")
    su.add_argument("folder", type=Path, help="where make_sounds.py put them (its --out)")
    su.add_argument("--server", required=True, help="the server's address, e.g. https://sheeets.example.com")
    su.add_argument("--index", type=Path, default=Path(__file__).resolve().parents[2] / "app" / "src" / "lib" / "sounds.json",
                    help="the index they were made for (default: the checkout's app/src/lib/sounds.json)")
    su.add_argument("--name", default=None, help="the account to sign in as (password: $SHEEETS_PASSWORD, or asked)")
    su.add_argument("--token", default=None, help="a device's token instead of signing in (default: $SHEEETS_TOKEN)")

    from .server import feedback_cli

    feedback_cli.add_parser(subs)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "engines":
        return _engines()
    if args.command in ("serve", "add-worker", "worker"):
        return _server(args)
    if args.command == "sounds-upload":
        import os

        from .server import sounds_upload

        return sounds_upload.main(args.folder, args.server, args.index, args.name, args.token or os.environ.get("SHEEETS_TOKEN"))
    if args.command == "feedback":
        from .server import feedback_cli

        return feedback_cli.run(args)
    dpi = args.dpi if args.dpi == "auto" else float(args.dpi)
    if args.command == "inspect":
        return _inspect(args, dpi)
    if args.command == "parts":
        return _parts(args, dpi)
    if args.command in ("retype", "transcribe"):
        from .recognize.card import CardGone

        try:
            return (_retype if args.command == "retype" else _transcribe)(args, dpi)
        except CardGone as gone:
            print(f"COPISTERIA_DEVICE is cuda and the graphics card cannot be used ({gone}). "
                  "Set it to cpu to read on the processor.", file=sys.stderr)
            return 1
    return _extract(args, dpi)


def _server(args) -> int:
    import os

    from .server.config import Settings

    settings = Settings.from_env()
    if getattr(args, "data", None):
        settings.data = Path(args.data)
    if args.command == "add-worker":
        from .server import auth
        from .server.store import Store

        store = Store(settings)
        with store.db() as db:
            account = db.execute("SELECT id FROM accounts LIMIT 1").fetchone()
        if account is None:
            print("Create the account first, in the web interface.", file=sys.stderr)
            return 1
        print("Worker token (shown once; give it to the worker as SHEEETS_WORKER_TOKEN):")
        print(auth.new_token(store, account[0], args.label, kind="worker"))
        return 0
    if args.command == "serve":
        import uvicorn

        from .server import jobs
        from .server.app import create_app, proxy_options
        from .server import auth

        try:
            proxies = proxy_options()
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        app = create_app(settings)
        requeued = jobs.recover(app.state.store)
        if requeued:
            print(f"{requeued} interrupted job(s) put back in the queue", file=sys.stderr)
        if settings.snapshot_hours > 0:
            from .server import snapshot

            snapshot.every(settings.data, settings.snapshot_hours)
        if not auth.accounts_exist(app.state.store):
            print(f"No account yet. Setup code: {app.state.setup_code}", file=sys.stderr)
        uvicorn.run(app, host=args.host, port=args.port, **proxies)
        return 0
    from .server import worker

    token = args.token or os.environ.get("SHEEETS_WORKER_TOKEN", "")
    if not token:
        print("Give the worker its token with --token or SHEEETS_WORKER_TOKEN.", file=sys.stderr)
        return 1
    return worker.main(args.server, token, Path(args.workdir), jobs=args.jobs, once=args.once)


def _transcribe(args, dpi) -> int:
    from .transcribe import transcribe

    from . import several_parts, two_engines

    progress = None if args.quiet else (lambda line: print(f"  {line}", file=sys.stderr))
    options = dict(
        pages=args.pages, dpi=300.0 if dpi == "auto" else dpi,
        readings=(int(args.readings) if args.readings.isdigit()
                  else [name.strip() for name in args.readings.split(",") if name.strip()]),
        workdir=args.workdir, reuse=args.reuse,
        jobs=args.jobs, preview=not args.no_preview, title=args.title,
        progress=progress,
        # a second witness for a title the page's own type hides (`front_matter.in_name`)
        name=Path(args.score).stem if Path(args.score).is_file() else "",
    )
    if args.engine is None and two_engines.both_available():
        result = several_parts.read(args.score, two_engines.read_with_two_engines, out=args.out,
                                    thorough=args.thorough, **options)
    else:
        result = several_parts.read(args.score, transcribe, out=args.out, engine=args.engine,
                                    **options)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(result.summary())
    print(f"  musicxml: {result.musicxml}")
    print(f"  doubts:   {result.report}")
    if result.preview:
        print(f"  preview:  {result.preview}  (repaired to engrave; not the product)")
    kinds: dict[str, int] = {}
    for doubt in result.doubts:
        kinds[doubt.kind] = kinds.get(doubt.kind, 0) + 1
    for kind, count in sorted(kinds.items(), key=lambda item: -item[1]):
        print(f"    {count:>4}  {kind}")
    return 0


def _inspect(args, dpi) -> int:
    _, detected, used_dpi = analyse(args.score, pages=args.pages, dpi=dpi)
    print(f"{args.score}: rendered at {used_dpi:g} dpi")
    total = 0
    for page in detected:
        counts = [len(s) for s in page.systems]
        total += sum(counts)
        space_mm = page.space / used_dpi * 25.4 if page.space else 0.0
        print(
            f"  {page.page.label}: systems={len(page.systems)} staves={counts} "
            f"space={page.space:.1f}px ({space_mm:.2f}mm) skew={page.skew_deg:+.2f}deg"
            + ("" if page.systems else f"  <- {page.notes.get('reason', 'nothing found')}")
        )
    print(f"  total staves: {total}")
    if args.overlay:
        n = _write_overlays(detected, Path(args.overlay))
        print(f"  wrote {n} overlay page(s) to {args.overlay}")
    if args.labels:
        n = _write_labels(detected, Path(args.labels))
        print(f"  wrote {n} label strip(s) to {args.labels}")
    return 0


def _extract(args, dpi) -> int:
    setup = PageSetup(
        size=args.page, landscape=args.landscape, margin_mm=args.margin_mm,
        gap_mm=args.gap_mm, staff_mm=args.staff_mm,
    )
    progress = None if args.quiet else (lambda line: print(f"  {line}", file=sys.stderr))
    extraction = extract_part(
        args.score, part=args.part, out=args.out, pages=args.pages, dpi=dpi,
        setup=setup, part_name=args.name, title=args.title, pad_spaces=args.pad,
        labels=args.labels, show_sources=args.show_sources, progress=progress,
    )
    for warning in extraction.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    pieces = len(extraction.segments)
    pages = len(extraction.pages_used)
    print(f"{extraction.part_name}: {pieces} piece(s) from {pages} page(s) -> {args.out}")
    return 0 if pieces else 1


def _retype(args, dpi) -> int:
    progress = None if args.quiet else (lambda line: print(f"  {line}", file=sys.stderr))
    result = retype(
        args.score, part=args.part, out=args.out, pages=args.pages, dpi=dpi,
        engine=args.engine, omr_dpi=args.omr_dpi, omr_staff_mm=args.omr_staff_mm,
        staff_size=args.staff_size, paper=args.page, landscape=args.landscape,
        part_name=args.name, title=args.title, read_from=args.read_from,
        workdir=args.workdir,
        reuse=args.reuse, jobs=args.jobs, proof=args.proof,
        progress=progress,
    )
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(result.summary())
    print(f"  fresh engraving: {result.fresh_pdf}")
    print(f"  musicxml:        {result.musicxml}")

    if result.spans:
        print("  score page -> measures (bars seen in the scan / measures read):")
        for span in result.spans:
            seen = result.bars_by_page.get(span.source_page)
            suspect = sum(1 for c in result.bad_measures
                          if span.first_measure <= c.number <= span.last_measure)
            flag = f"  {suspect} suspect" if suspect else ""
            print(f"    p{span.source_page:<4} {span.first_measure:>4}-{span.last_measure:<4} "
                  f"({seen} / {span.measures}){flag}")

    bad = result.bad_measures
    if bad:
        shown = ", ".join(
            f"{c.number}(p{result.page_of(c.number)})" for c in bad[:15]
        )
        more = f" (+{len(bad) - 15} more)" if len(bad) > 15 else ""
        print(f"  measures to proofread: {shown}{more}")
    if result.proof_pdf:
        print(f"  proof sheet:     {result.proof_pdf}")
    if args.report:
        import json

        Path(args.report).write_text(json.dumps(result.report(), indent=2))
        print(f"  report:          {args.report}")
    if not result.trustworthy:
        print("  read it against the scan before playing from it")
    return 0


def _parts(args, dpi) -> int:
    from . import book

    _, detected, _ = analyse(args.score, pages=args.pages, dpi=dpi)
    found = book.split(detected, source_name=args.score)
    if not found.parts:
        print("no parts found; is there a title at the top of each part's first page?")
        return 1
    print(f"{args.score}: {len(found.parts)} part(s), title read as {found.title!r}")
    for part in found.parts:
        print(f"  p{part.first_page:<4}{part.pages:<10} {part.count:>3} page(s)  {part.name}")
    if args.split:
        written = book.write_parts(args.score, found, Path(args.split))
        print(f"  wrote {len(written)} file(s) to {args.split}")
    if args.manifest:
        import json

        Path(args.manifest).write_text(
            json.dumps({"cases": found.as_cases(str(Path(args.score).resolve()))}, indent=2)
        )
        print(f"  manifest: {args.manifest}")
    return 0


def _engines() -> int:
    from .engrave import LilyPondEngraver
    from .recognize import _REGISTRY

    print("optical music recognition:")
    for name in sorted(_REGISTRY):
        engine = _REGISTRY[name]
        mark = "yes" if engine.available() else "no "
        print(f"  [{mark}] {name}")
    engraver = LilyPondEngraver()
    print("engraver:")
    print(f"  [{'yes' if engraver.available() else 'no '}] lilypond "
          f"{engraver.version()}")
    if not engraver.available():
        print("      needed by `retype`; install lilypond (it brings musicxml2ly)")
    return 0


def _write_overlays(detected, folder: Path) -> int:
    from PIL import Image, ImageDraw

    folder.mkdir(parents=True, exist_ok=True)
    for page in detected:
        image = Image.fromarray(page.image).convert("RGB")
        draw = ImageDraw.Draw(image)
        for system in page.systems:
            for staff in system.staves:
                draw.rectangle(
                    [staff.x0, staff.top, staff.x1, staff.bottom],
                    outline=(200, 40, 40), width=2,
                )
                for tag, x in ((str(staff.index), staff.x0 - 60),
                               (str(staff.index - len(system.staves)), staff.x1 + 12)):
                    draw.text((max(0, x), staff.top - 4), tag, fill=(20, 90, 200))
        image.save(folder / f"{page.page.label}-staves.png")
    return len(detected)


def _write_labels(detected, folder: Path) -> int:
    from PIL import Image

    from .ocr import label_box

    folder.mkdir(parents=True, exist_ok=True)
    written = 0
    for page in detected:
        for system in page.systems:
            for i in range(len(system.staves)):
                x0, y0, x1, y1 = label_box(system, i, page.image)
                if x1 <= x0 or y1 <= y0:
                    continue
                Image.fromarray(page.image[y0:y1, x0:x1]).save(
                    folder / f"{page.page.label}-s{system.index}-{i:02d}.png"
                )
                written += 1
    return written


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
