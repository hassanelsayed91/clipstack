"""ClipStack core engine.

A local clipboard history:
  * every clipboard change is stored in a SQLite database on this machine only
  * search, pin, copy back, delete, clear
  * a watcher polls the clipboard and records what changed
  * a small heuristic keeps obvious secrets out of the history
  * nothing ever leaves the machine - no network code at all

The clipboard reader/writer live behind two functions so the history can be
tested without touching the real clipboard.
"""

from __future__ import annotations

import ctypes
import os
import re
import sqlite3
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Optional

APP_NAME = "ClipStack"
VERSION = "1.0.0"
PROJECT_URL = "https://github.com/hassanelsayed91/clipstack"

DEFAULT_MAX_ITEMS = 200
DEFAULT_INTERVAL = 0.5
MAX_TEXT_LENGTH = 100_000

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

# a single long token that mixes letters and digits is probably a password
_SECRET_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9!@#$%^&*_\-+=.]{12,}$")


# --------------------------------------------------------------------------- #
# paths
# --------------------------------------------------------------------------- #
def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


def db_path() -> Path:
    return data_dir() / "clipstack.db"


# --------------------------------------------------------------------------- #
# entries
# --------------------------------------------------------------------------- #
@dataclass
class Entry:
    id: int
    text: str
    created_at: float
    pinned: bool = False
    count: int = 1

    @property
    def preview(self) -> str:
        """One short line for the UI."""
        text = self.text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
        text = " ".join(text.split())
        return text[:120] + ("…" if len(text) > 120 else "")

    @property
    def when(self) -> str:
        return datetime.fromtimestamp(self.created_at).strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
# store
# --------------------------------------------------------------------------- #
class Store:
    """A tiny SQLite-backed clipboard history."""

    def __init__(self, path: str | os.PathLike | None = None, max_items: int = DEFAULT_MAX_ITEMS):
        self.path = Path(path) if path else db_path()
        self.max_items = max_items
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _session(self):
        """A connection that is always closed again (Windows keeps the file
        locked otherwise, which would break temp folders and uninstalling)."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._session() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    text       TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    pinned     INTEGER NOT NULL DEFAULT 0,
                    count      INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_created ON entries(created_at)")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_text ON entries(text)")

    # -- write ------------------------------------------------------------ #
    def add(self, text: str, pinned: bool = False) -> Optional[Entry]:
        """Store a clipboard item. Identical text is moved to the top instead
        of being duplicated. Returns None when the text is not worth keeping."""
        if text is None:
            return None
        text = text.replace("\x00", "")
        if not text.strip():
            return None
        if len(text) > MAX_TEXT_LENGTH:
            text = text[:MAX_TEXT_LENGTH]

        now = time.time()
        with self._session() as conn:
            row = conn.execute("SELECT id, count FROM entries WHERE text = ?", (text,)).fetchone()
            if row:
                conn.execute(
                    "UPDATE entries SET created_at = ?, count = count + 1, pinned = ? WHERE id = ?",
                    (now, 1 if pinned else 0, row["id"]),
                )
                entry_id = int(row["id"])
                count = int(row["count"]) + 1
            else:
                cursor = conn.execute(
                    "INSERT INTO entries (text, created_at, pinned, count) VALUES (?, ?, ?, 1)",
                    (text, now, 1 if pinned else 0),
                )
                entry_id = int(cursor.lastrowid)
                count = 1
            self._prune(conn)
        return Entry(id=entry_id, text=text, created_at=now, pinned=pinned, count=count)

    def _prune(self, conn: sqlite3.Connection) -> None:
        """Keep the history at max_items; pinned entries are never pruned."""
        total = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        if total <= self.max_items:
            return
        conn.execute(
            """
            DELETE FROM entries WHERE id IN (
                SELECT id FROM entries WHERE pinned = 0
                ORDER BY created_at ASC LIMIT ?
            )
            """,
            (total - self.max_items,),
        )

    def delete(self, entry_id: int) -> bool:
        with self._session() as conn:
            cursor = conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            return cursor.rowcount > 0

    def set_pinned(self, entry_id: int, pinned: bool = True) -> bool:
        with self._session() as conn:
            cursor = conn.execute(
                "UPDATE entries SET pinned = ? WHERE id = ?", (1 if pinned else 0, entry_id)
            )
            return cursor.rowcount > 0

    def clear(self, keep_pinned: bool = True) -> int:
        with self._session() as conn:
            if keep_pinned:
                cursor = conn.execute("DELETE FROM entries WHERE pinned = 0")
            else:
                cursor = conn.execute("DELETE FROM entries")
            return cursor.rowcount

    # -- read ------------------------------------------------------------- #
    def list(self, query: str = "", limit: int = 100, only_pinned: bool = False) -> list[Entry]:
        sql = "SELECT id, text, created_at, pinned, count FROM entries"
        params: list = []
        clauses = []
        if query:
            clauses.append("text LIKE ?")
            params.append(f"%{query}%")
        if only_pinned:
            clauses.append("pinned = 1")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY pinned DESC, created_at DESC LIMIT ?"
        params.append(limit)
        with self._session() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            Entry(id=int(row["id"]), text=row["text"], created_at=float(row["created_at"]),
                  pinned=bool(row["pinned"]), count=int(row["count"]))
            for row in rows
        ]

    def get(self, entry_id: int) -> Optional[Entry]:
        with self._session() as conn:
            row = conn.execute(
                "SELECT id, text, created_at, pinned, count FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
        if not row:
            return None
        return Entry(id=int(row["id"]), text=row["text"], created_at=float(row["created_at"]),
                     pinned=bool(row["pinned"]), count=int(row["count"]))

    def stats(self) -> dict:
        with self._session() as conn:
            total = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            pinned = conn.execute("SELECT COUNT(*) FROM entries WHERE pinned = 1").fetchone()[0]
            chars = conn.execute("SELECT COALESCE(SUM(LENGTH(text)), 0) FROM entries").fetchone()[0]
        return {"entries": total, "pinned": pinned, "characters": chars}


# --------------------------------------------------------------------------- #
# privacy helper
# --------------------------------------------------------------------------- #
def looks_sensitive(text: str) -> bool:
    """Very rough guess: long single tokens with letters and digits."""
    if not text:
        return True
    stripped = text.strip()
    if "\n" in stripped or " " in stripped:
        return False
    return bool(_SECRET_RE.match(stripped))


def should_keep(text: str, skip_secrets: bool = True) -> bool:
    if text is None:
        return False
    if not text.strip():
        return False
    if skip_secrets and looks_sensitive(text):
        return False
    return True


# --------------------------------------------------------------------------- #
# clipboard access (Windows) with a safe fallback
# --------------------------------------------------------------------------- #
def _win_api():
    """The Win32 functions we need, with correct 64-bit signatures."""
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
    except (AttributeError, OSError):
        return None

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_bool
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_bool
    try:
        user32.GetClipboardSequenceNumber.restype = ctypes.c_uint
    except AttributeError:
        pass

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    return user32, kernel32


def read_clipboard_text() -> Optional[str]:
    """Return the current clipboard text, or None when there is none."""
    api = _win_api()
    if api is None:
        return _read_clipboard_fallback()
    user32, kernel32 = api
    try:
        if not user32.OpenClipboard(None):
            return None
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return None
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                return None
            try:
                return ctypes.c_wchar_p(pointer).value
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:  # noqa: BLE001
        return None


def _read_clipboard_fallback() -> Optional[str]:
    """Best effort for other platforms (needs a display)."""
    try:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        finally:
            root.destroy()
    except Exception:  # noqa: BLE001
        return None


def write_clipboard_text(text: str) -> bool:
    """Put text back on the clipboard. Returns True on success."""
    api = _win_api()
    if api is None:
        return _write_clipboard_fallback(text)
    user32, kernel32 = api
    try:
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            data = ctypes.create_unicode_buffer(text)
            size = ctypes.sizeof(data)
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
            if not handle:
                return False
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                return False
            try:
                ctypes.memmove(pointer, data, size)
            finally:
                kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                return False
            return True
        finally:
            user32.CloseClipboard()
    except Exception:  # noqa: BLE001
        return False


def _write_clipboard_fallback(text: str) -> bool:
    try:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        try:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
            return True
        finally:
            root.destroy()
    except Exception:  # noqa: BLE001
        return False


def clipboard_sequence_number() -> int:
    """A number that changes whenever the clipboard changes (Windows only)."""
    api = _win_api()
    if api is None:
        return 0
    user32, _kernel32 = api
    try:
        return int(user32.GetClipboardSequenceNumber())
    except Exception:  # noqa: BLE001
        return 0


# --------------------------------------------------------------------------- #
# watcher
# --------------------------------------------------------------------------- #
class ClipboardWatcher:
    """Polls the clipboard and records what changed."""

    def __init__(
        self,
        store: Store,
        reader: Callable[[], Optional[str]] = read_clipboard_text,
        interval: float = DEFAULT_INTERVAL,
        skip_secrets: bool = True,
        on_new: Callable[[Entry], None] | None = None,
    ):
        self.store = store
        self.reader = reader
        self.interval = max(0.05, float(interval))
        self.skip_secrets = skip_secrets
        self.on_new = on_new
        self.last_text: Optional[str] = None
        self._stop = False
        self.captured = 0

    def stop(self) -> None:
        self._stop = True

    def poll_once(self) -> Optional[Entry]:
        """Read the clipboard once and store it if it is new."""
        text = self.reader()
        if text is None:
            return None
        if text == self.last_text:
            return None
        self.last_text = text
        if not should_keep(text, self.skip_secrets):
            return None
        entry = self.store.add(text)
        if entry and self.on_new:
            try:
                self.on_new(entry)
            except Exception:  # noqa: BLE001
                pass
        return entry

    def run(self, max_iterations: int | None = None) -> int:
        """Watch until stop() is called. Returns how many items were captured."""
        iteration = 0
        while not self._stop:
            entry = self.poll_once()
            if entry:
                self.captured += 1
            iteration += 1
            if max_iterations is not None and iteration >= max_iterations:
                break
            time.sleep(self.interval)
        return self.captured


# --------------------------------------------------------------------------- #
# helpers for the CLI/GUI
# --------------------------------------------------------------------------- #
def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num_bytes) < 1024 or unit == "GB":
            return f"{num_bytes:.0f} {unit}" if unit == "B" else f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} GB"


def format_entry(entry: Entry, index: int | None = None) -> str:
    prefix = f"{index:>3}. " if index is not None else ""
    pin = "*" if entry.pinned else " "
    return f"{prefix}[{entry.id:>4}]{pin} {entry.when}  {entry.preview}"
