# Folio — Web-based file manager

**[Build 007](#build-history)**

A multi-user college project with Flask, SQLite and vanilla JavaScript.

![Folio workspace](preview.png)

Press `/` to search. Use the sidebar to filter by file type and the toolbar to switch between list and grid views.
## Run locally

Install Python 3.10 or newer and extract the entire project ZIP. On Windows, double-click `Start-Folio.bat`. On macOS or Linux, install dependencies with `python3 -m pip install -r requirements.txt` and run `python3 serve.py` in the extracted folder. The launcher opens http://localhost:8000 automatically. Keep the terminal open while using Folio.

If you see “Directory listing for /”, press Ctrl+C in the old server terminal before launching Folio. The launcher serves only the app assets from its own folder.

## Demo

1. Create a folder, open it and drop in two files. Click a filename to download a copy.
2. Star a file, rename it and reload. Search by name across folders or open Starred.
3. Return to My files and trash the folder. Restore it from Trash to recover its contents.

## Design and limits


Account data lives in ~/.folio/files.sqlite3 on the server computer. The 32 MB limit includes trash. Use the folder menu to set a password. Locks restrict app access. The database is not encrypted.

## Browser test

With Python installed, run `python -m pip install playwright`, then `python -m playwright install chromium` and `python smoke.py`. The test uses an isolated browser profile and a temporary local server.

## Build history

| Build | Changes |
| --- | --- |
| 007 | Added accounts, private workspaces, profile editing and password-protected folders backed by Flask and SQLite. |
| 006 | Added selection, cut, copy, paste, keyboard shortcuts, previews, text editing and ZIP tools. |
| 005 | Added themes, file icons, storage meter, context menus, animated dialogs and notifications. |
| 004 | Added a Windows launcher and a localhost server that serves only Folio assets. |
| 003 | Added build tracking and a change history to the README. |
| 002 | Added grid view, file filters, a search shortcut and an illustrated upload area. |
| 001 | Introduced local file storage, folders, uploads, downloads, search, stars and trash recovery. |
