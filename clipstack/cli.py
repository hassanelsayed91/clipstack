"""Command line interface for ClipStack."""

from __future__ import annotations

import argparse
import signal
import sqlite3
import sys
import time
from pathlib import Path

from . import core
from .core import Store

BANNER = "ClipStack {v} - your clipboard history, stored only on this PC".format(v=core.VERSION)


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def _store(args: argparse.Namespace) -> Store:
    return Store(args.db, max_items=args.max_items)


def cmd_list(args: argparse.Namespace) -> int:
    store = _store(args)
    entries = store.list(query=args.search or "", limit=args.limit, only_pinned=args.pinned)
    print(f"\n{BANNER}\n")
    if not entries:
        print("  history is empty.\n")
        return 0
    for index, entry in enumerate(entries, start=1):
        print("  " + core.format_entry(entry, index))
    print(f"\n  {len(entries)} item(s)\n")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    store = _store(args)
    entries = store.list(query=args.text, limit=args.limit)
    print(f"\n{BANNER}\n  search: {args.text}\n")
    if not entries:
        print("  nothing found.\n")
        return 0
    for index, entry in enumerate(entries, start=1):
        print("  " + core.format_entry(entry, index))
    print(f"\n  {len(entries)} item(s)\n")
    return 0


def cmd_copy(args: argparse.Namespace) -> int:
    store = _store(args)
    entry = store.get(args.id)
    if entry is None:
        print(f"error: no entry with id {args.id}", file=sys.stderr)
        return 1
    if not core.write_clipboard_text(entry.text):
        print("error: could not write to the clipboard", file=sys.stderr)
        return 1
    print(f"  copied entry {entry.id} back to the clipboard.")
    return 0


def cmd_pin(args: argparse.Namespace) -> int:
    store = _store(args)
    pinned = not args.unpin
    if not store.set_pinned(args.id, pinned):
        print(f"error: no entry with id {args.id}", file=sys.stderr)
        return 1
    print(f"  entry {args.id} is now {'pinned' if pinned else 'unpinned'}.")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    store = _store(args)
    if not store.delete(args.id):
        print(f"error: no entry with id {args.id}", file=sys.stderr)
        return 1
    print(f"  entry {args.id} deleted.")
    return 0


def cmd_clear(args: argparse.Namespace) -> int:
    store = _store(args)
    removed = store.clear(keep_pinned=not args.all)
    print(f"  removed {removed} item(s)."
          + ("" if args.all else " (pinned items were kept)"))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    store = _store(args)
    stats = store.stats()
    print(f"\n{BANNER}\n")
    print(f"  database: {store.path}")
    print(f"  entries:  {stats['entries']}")
    print(f"  pinned:   {stats['pinned']}")
    print(f"  size:     {core.human_size(stats['characters'])}\n")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    store = _store(args)
    watcher = core.ClipboardWatcher(store, interval=args.interval,
                                    skip_secrets=not args.keep_secrets)

    def on_new(entry):
        print(f"  [{entry.when}] #{entry.id}  {entry.preview}")

    watcher.on_new = on_new
    print(f"\n{BANNER}")
    print(f"  watching the clipboard every {args.interval}s - Ctrl+C to stop\n")

    def stop(_signum=None, _frame=None):
        watcher.stop()

    try:
        signal.signal(signal.SIGINT, stop)
    except (ValueError, AttributeError):
        pass
    try:
        watcher.run()
    except KeyboardInterrupt:
        watcher.stop()
    print(f"\n  captured {watcher.captured} new item(s).\n")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    try:
        from .gui import main as gui_main
    except ImportError as exc:
        print(f"Tkinter is not available: {exc}", file=sys.stderr)
        return 1
    gui_main(args.db)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clipstack",
        description="A local clipboard history: search, pin and copy back what you copied.",
    )
    parser.add_argument("--version", action="version", version=f"ClipStack {core.VERSION}")
    parser.add_argument("--db", help="path to the history database")
    parser.add_argument("--max-items", type=int, default=core.DEFAULT_MAX_ITEMS,
                        help="how many items to keep (default 200)")

    sub = parser.add_subparsers(dest="command", required=True)

    list_cmd = sub.add_parser("list", help="show the history")
    list_cmd.add_argument("-s", "--search", help="only show items containing this text")
    list_cmd.add_argument("-n", "--limit", type=int, default=50)
    list_cmd.add_argument("--pinned", action="store_true", help="only pinned items")
    list_cmd.set_defaults(func=cmd_list)

    search = sub.add_parser("search", help="search the history")
    search.add_argument("text", nargs="?", default="", help="text to look for")
    search.add_argument("-n", "--limit", type=int, default=50)
    search.set_defaults(func=cmd_search)

    copy_cmd = sub.add_parser("copy", help="copy an entry back to the clipboard")
    copy_cmd.add_argument("id", type=int)
    copy_cmd.set_defaults(func=cmd_copy)

    pin = sub.add_parser("pin", help="pin an entry so it is never pruned")
    pin.add_argument("id", type=int)
    pin.add_argument("--unpin", action="store_true")
    pin.set_defaults(func=cmd_pin)

    delete = sub.add_parser("delete", help="delete one entry")
    delete.add_argument("id", type=int)
    delete.set_defaults(func=cmd_delete)

    clear = sub.add_parser("clear", help="clear the history")
    clear.add_argument("--all", action="store_true", help="also remove pinned entries")
    clear.set_defaults(func=cmd_clear)

    stats = sub.add_parser("stats", help="show database statistics")
    stats.set_defaults(func=cmd_stats)

    watch = sub.add_parser("watch", help="capture the clipboard until you stop it")
    watch.add_argument("--interval", type=float, default=core.DEFAULT_INTERVAL,
                       help="seconds between checks (default 0.5)")
    watch.add_argument("--keep-secrets", action="store_true",
                       help="also store items that look like passwords")
    watch.set_defaults(func=cmd_watch)

    gui = sub.add_parser("gui", help="open the desktop app")
    gui.set_defaults(func=cmd_gui)

    return parser


def main(argv: list[str] | None = None) -> int:
    _utf8_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except sqlite3.Error as exc:  # pragma: no cover
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
