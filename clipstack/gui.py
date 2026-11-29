"""Tkinter desktop app for ClipStack."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from . import core
from .core import Entry, Store


class App:
    def __init__(self, db: str | None = None) -> None:
        self.root = tk.Tk()
        self.root.title("ClipStack")
        self.root.geometry("900x620")
        self.root.minsize(720, 480)

        self.store = Store(db)
        self.search_var = tk.StringVar()
        self.watching_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Ready.")
        self.watcher: core.ClipboardWatcher | None = None
        self._thread: threading.Thread | None = None
        self._stop = False

        self._build()
        self._refresh()

    # ------------------------------------------------------------------ ui
    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Search:").pack(side="left")
        entry = ttk.Entry(top, textvariable=self.search_var, width=40)
        entry.pack(side="left", padx=4)
        entry.bind("<KeyRelease>", lambda _event: self._refresh())
        ttk.Button(top, text="Refresh", command=self._refresh).pack(side="left", padx=4)
        ttk.Checkbutton(top, text="Watch clipboard", variable=self.watching_var,
                        command=self._toggle_watch).pack(side="right", padx=8)

        frame = ttk.Frame(self.root, padding=(8, 0, 8, 0))
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, columns=("id", "text", "when", "pin"), show="headings")
        self.tree.heading("id", text="ID")
        self.tree.heading("text", text="Clipboard")
        self.tree.heading("when", text="When")
        self.tree.heading("pin", text="Pinned")
        self.tree.column("id", width=50, anchor="e")
        self.tree.column("text", width=560)
        self.tree.column("when", width=150)
        self.tree.column("pin", width=60, anchor="center")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _event: self._copy())

        bar = ttk.Frame(self.root, padding=8)
        bar.pack(fill="x")
        ttk.Button(bar, text="Copy back", command=self._copy).pack(side="left", padx=2)
        ttk.Button(bar, text="Pin / Unpin", command=self._toggle_pin).pack(side="left", padx=2)
        ttk.Button(bar, text="Delete", command=self._delete).pack(side="left", padx=2)
        ttk.Button(bar, text="Clear history", command=self._clear).pack(side="left", padx=2)
        ttk.Label(bar, textvariable=self.status_var).pack(side="right")

    # ------------------------------------------------------------- actions
    def _selected(self) -> Entry | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("ClipStack", "Select an item first.")
            return None
        entry_id = int(self.tree.item(selection[0], "values")[0])
        return self.store.get(entry_id)

    def _refresh(self) -> None:
        query = self.search_var.get().strip()
        entries = self.store.list(query=query, limit=500)
        self.tree.delete(*self.tree.get_children())
        for entry in entries:
            self.tree.insert("", "end", values=(entry.id, entry.preview, entry.when,
                                               "yes" if entry.pinned else ""))
        stats = self.store.stats()
        self.status_var.set(f"{stats['entries']} item(s) | {stats['pinned']} pinned | "
                            f"{core.human_size(stats['characters'])}")

    def _copy(self) -> None:
        entry = self._selected()
        if entry is None:
            return
        if core.write_clipboard_text(entry.text):
            self.status_var.set(f"copied #{entry.id} to the clipboard")
        else:
            messagebox.showerror("ClipStack", "Could not write to the clipboard.")

    def _toggle_pin(self) -> None:
        entry = self._selected()
        if entry is None:
            return
        self.store.set_pinned(entry.id, not entry.pinned)
        self._refresh()

    def _delete(self) -> None:
        entry = self._selected()
        if entry is None:
            return
        self.store.delete(entry.id)
        self._refresh()

    def _clear(self) -> None:
        if not messagebox.askyesno("Clear history", "Remove every item (pinned ones too)?"):
            return
        removed = self.store.clear(keep_pinned=False)
        self.status_var.set(f"removed {removed} item(s)")
        self._refresh()

    def _toggle_watch(self) -> None:
        if self.watching_var.get():
            self._start_watch()
        else:
            self._stop_watch()

    def _start_watch(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        def on_new(_entry):
            self.root.after(0, self._refresh)

        watcher = core.ClipboardWatcher(self.store, on_new=on_new)
        self.watcher = watcher
        self._thread = threading.Thread(target=watcher.run, daemon=True)
        self._thread.start()
        self.status_var.set("watching the clipboard...")

    def _stop_watch(self) -> None:
        if self.watcher:
            self.watcher.stop()
        self.status_var.set("watching stopped")

    def run(self) -> None:
        self.root.mainloop()
        self._stop_watch()


def main(db: str | None = None) -> None:
    App(db).run()


if __name__ == "__main__":
    main()
