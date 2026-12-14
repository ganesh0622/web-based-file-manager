"""Local Folio launcher. Requires Python 3.8+."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parent
ASSETS = {'index.html', 'app.js', 'style.css', 'folder.svg', 'fflate.js'}


class FolioHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = urlsplit(self.path).path
        name = 'index.html' if path == '/' else path[1:]
        if name not in ASSETS or not (ROOT / name).is_file():
            self.send_error(404)
            return None
        self.directory = str(ROOT)
        self.path = '/' + name
        return super().send_head()


if __name__ == '__main__':
    if not all((ROOT / name).is_file() for name in ASSETS):
        raise SystemExit('Extract the complete Folio project before launching.')
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 8000), FolioHandler)
    except OSError as error:
        raise SystemExit(f'Cannot start Folio. Stop any server using port 8000 and retry. {error}')
    with server:
        url = 'http://localhost:8000/'
        print(f'Open {url} in your browser. Press Ctrl+C to stop Folio.')
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
