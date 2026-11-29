# Changelog

## 1.0.0 (2026-11-29)

- Initial release.
- Local clipboard history in SQLite (no network code at all).
- Search, pin, copy back, delete and clear.
- Duplicate text is moved to the top instead of being stored twice.
- Pinned entries are never pruned; the history is capped at 200 items.
- Rough secret heuristic to keep obvious passwords out of the history.
- `watch` command and a desktop app with a live "watch clipboard" toggle.
- Tkinter desktop app and CLI. No runtime dependencies.