# ClipStack

Your clipboard history, stored only on this PC.

![screenshot](docs/screenshot.png)

## Problem

You copied a command, a link or a phone number - and thirty seconds later it is
gone. Windows keeps only one clipboard entry, and the built-in history is
awkward to use and disappears when you log off. ClipStack keeps a local history
you can search, pin and copy back with two keystrokes.

## Features

- Captures every clipboard change (text only) into a local SQLite database.
- Search the history instantly.
- Pin the entries you never want to lose (pinned items are never pruned).
- Copy any entry back to the clipboard.
- Delete one entry or clear the whole history in one click.
- Duplicate text is moved to the top instead of filling the list.
- A size limit keeps the database small (200 items by default).
- A rough heuristic keeps obvious passwords out of the history.
- Desktop app (Tkinter) and CLI. No runtime dependencies, no network code.

## Install

Download `ClipStack.exe` from the
[Releases](https://github.com/hassanelsayed91/clipstack/releases) page, or run
from source:

```powershell
git clone https://github.com/hassanelsayed91/clipstack.git
cd clipstack
python -m clipstack gui
```

## Examples

```powershell
# capture the clipboard until you press Ctrl+C
clipstack watch

# show the last 50 items
clipstack list

# search
clipstack search invoice

# copy an entry back (the ID is shown by list)
clipstack copy 42

# pin / unpin
clipstack pin 42
clipstack unpin 42

# remove one item, or everything
clipstack delete 42
clipstack clear
clipstack clear --all

# database statistics
clipstack stats
```

## Safety and privacy

- The history lives in a single SQLite file in `%LOCALAPPDATA%\ClipStack`. It
  never leaves your machine - ClipStack contains no network code at all.
- `clipstack clear` wipes the history in one command.
- Obvious secrets (a long single token with letters and digits) are skipped by
  default; `--keep-secrets` turns that off.
- ClipStack cannot see what you copy from password managers, and it cannot
  decrypt passwords - it only stores plain text that arrives on the clipboard.
- Deleting the database file removes everything.

## Arabic / العربية

**ClipStack** تاريخ الحافظة على جهازك فقط. يتم التقاط كل نص تنسخه وحفظه في
قاعدة بيانات SQLite محلية، مع بحث فوري، تثبيت العناصر المهمة (لا تُحذف أبدًا)،
وإعادة النسخ بضغطة، وحذف عنصر واحد أو مسح الكل. لا يوجد أي اتصال بالإنترنت.
تُتخطّى القيم التي تبدو مثل كلمات مرور تلقائيًا. واجهة رسومية + سطر أوامر.

## License

MIT
