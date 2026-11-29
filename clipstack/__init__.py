"""ClipStack - a local clipboard history."""

from .core import (
    VERSION,
    ClipboardWatcher,
    Entry,
    Store,
    clipboard_sequence_number,
    format_entry,
    human_size,
    looks_sensitive,
    read_clipboard_text,
    should_keep,
    write_clipboard_text,
)

__all__ = [
    "VERSION", "ClipboardWatcher", "Entry", "Store", "clipboard_sequence_number",
    "format_entry", "human_size", "looks_sensitive", "read_clipboard_text",
    "should_keep", "write_clipboard_text",
]
__version__ = VERSION
