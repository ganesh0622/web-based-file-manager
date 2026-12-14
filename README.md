# Folio — Web-based file manager

**[Build 010](#build-history)**

Folio is a self-hosted personal file manager built with HTML, CSS, JavaScript, Flask and SQLite. Each user signs into a private workspace on the computer running the server.

![Folio showing a folder, an archive and an editable text file](preview.png)

## Run locally

Use Python 3.10 or newer. Download and **extract the complete project ZIP**. Stop any old server on port 8000 with Ctrl+C.

- **Windows** — Double-click `Start-Folio.bat`. The launcher creates a virtual environment in the project folder and installs dependencies. Internet access is required for first setup.
- **macOS and Linux** — Open a terminal in the project folder and run the following commands.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python serve.py
```

Keep the terminal open. Visit http://localhost:8000 if your browser does not open automatically. Choose **Create account** and pick a password of at least eight characters. Use the button with your username to change your display name or sign out.

If you see “Directory listing for /”, stop the old server immediately. Use the launcher above. Folio requires its Python API and cannot run from a static file server.

## Import from Builds 001–006

Use the same browser profile, hostname and port as before. Choose your username → **Import browser files**. Confirm only if the old files are yours. This copies all old IndexedDB records including trash into the account and leaves the originals in the browser. Importing again creates duplicates. Old browser storage is shared by anyone using that browser profile.

## Workspace guide

1. Create a folder. Drop in files or use **New text**. Click a filename to preview it. Images, audio, video and PDFs depend on browser support. Edit UTF-8 text files up to 1 MB. The download arrow saves a local copy.
2. Check multiple items and choose **Copy** or **Cut**. Open a destination under **My files** and choose **Paste**. Use Ctrl or Cmd with A, C, X and V. Delete moves selected items to trash. Escape clears the selection. Press `/` to search.
3. Right-click or use **•••** to compress items or extract a ZIP. Extraction supports stored and deflated entries up to 300 entries, 20 MB expanded and 24 path levels. ZIP creation uses [fflate 0.8.2](fflate-LICENSE).
4. Use a folder’s **•••** menu to set a password. Open the folder to unlock it. Choose **Lock all** from an unlocked folder menu to relock protected folders. Sign-out also relocks them. Store passwords safely because there is no recovery flow.
5. Choose **Share link** on a file outside protected folders. Choose 1 hour, 24 hours or 7 days, an optional password and a download limit. Links serve the current file version. Five incorrect password attempts revoke a link. A download counts when the server issues the file, even if interrupted. Send the password separately. Reload **Shared** to check limits and expiry. Replace or revoke a link from the file menu. Trashing or protecting the containing folder revokes it.
6. Open **Activity** for the last 100 recorded file changes, lock actions and link events. Use the theme toggle and list/grid controls to change the view.

## Private phone transfers

**Receive** creates a one-use invitation to send one file up to 32 MiB into the root of **My files**. It expires in 10 minutes. Keep the dialog open until the upload completes. Cancel to revoke it. Only share the invitation with a sender you trust. Incoming files are not scanned. Without a private HTTPS address, the link works in another browser on this computer only.

### Set up QR transfers on Windows

1. Connect the computer and phone to the same private Tailscale network. Install [Tailscale](https://tailscale.com/download) on both devices and restrict access to trusted devices. Enable HTTPS if prompted. Tailscale HTTPS certificates publish the machine DNS name in public certificate logs.
2. In PowerShell, configure [Tailscale Serve](https://tailscale.com/kb/1242/tailscale-serve) on an unused HTTPS endpoint. Only forward the transfer gateway on port **8001**. Keep the workspace on port **8000** private. Avoid public tunnels, Funnel and router port forwarding.

   ```powershell
   tailscale serve --bg http://127.0.0.1:8001
   ```

3. Stop Folio. Open PowerShell in the extracted project folder. Replace the example address with the HTTPS origin printed by Serve, without a path. Use only an address you control, since it receives private tokens.

   ```powershell
   $env:FOLIO_TRANSFER_URL = "https://your-computer.your-network.ts.net"
   .\Start-Folio.bat
   ```

4. Click **Receive** and scan the QR code on your connected phone. Choose a file and tap **Send file**. The phone can only upload through the invitation. To send a file to the phone, create a **Share link** and scan its QR code instead.
5. To disable transfers, stop Folio, close the PowerShell session and restart with the normal launcher. Remove the dedicated Serve rule with `tailscale serve --https=443 off` if you created it solely for Folio.

On macOS or Linux, use the same private proxy and launch with `FOLIO_TRANSFER_URL=https://your-computer.your-network.ts.net python serve.py` from the active virtual environment. The optional loopback gateway accepts only tokenized upload and download routes. A private proxy can log those URLs. Treat the URLs as secrets. QR images are generated locally.

## Storage and privacy

The launcher binds to the loopback interface only. Keep the workspace off the public internet. It allows registration and one signed-in session per account. Restarting the server ends sessions.

The SQLite database lives at `~/.folio/files.sqlite3` (under the Windows user profile on Windows). Stop the server before copying it for backup. Passwords use salted PBKDF2 hashes. Folder locks control app access. Files are unencrypted on disk and accessible to anyone who can read the database. Keep independent backups.

Each account holds up to 1 GiB or 1,500 items including trash. The browser loads metadata first and fetches file contents on demand. Upload up to 32 MiB at a time. Recent shows the last 30 added or edited files. Shared lists active downloads. Drag files onto folders to move them. Reload if another tab changes the workspace.

Before upgrading from Build 008, stop the old server and back up the database. Startup converts inline data to separate SQLite blobs in a transaction. Older versions require restoring the backup.

## Tests

Run `python test_storage.py` and `python test_transfer.py` in the project environment for migration and transfer checks. Both use temporary databases.

In the project environment with dependencies installed, run `python -m pip install playwright`, `python -m playwright install chromium` and `python smoke.py`. The test uses a temporary database and isolated Chromium profiles.

## Build history

| Build | Changes |
| --- | --- |
| 010 | Added private QR transfers, single-use uploads, password-protected download links, expiry controls and download limits. |
| 009 | Moved contents to on-demand storage, raised account capacity to 1 GiB and added Recent, Shared and drag-to-move. |
| 008 | Added persistent sharing with expiring links, activity history, legacy imports and expanded account and file tests. |
| 007 | Added accounts, private workspaces, profile editing and password-protected folders backed by Flask and SQLite. |
| 006 | Added selection, cut, copy, paste, keyboard shortcuts, previews, text editing and ZIP tools. |
| 005 | Added themes, file icons, storage meter, context menus, animated dialogs and notifications. |
| 004 | Added a Windows launcher and a localhost server that serves only Folio assets. |
| 003 | Added build tracking and a change history to the README. |
| 002 | Added grid view, file filters, a search shortcut and an illustrated upload area. |
| 001 | Introduced local file storage, folders, uploads, downloads, search, stars and trash recovery. |
