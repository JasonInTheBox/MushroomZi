"""Serve Next.js's production export on loopback for the browser smoke tests."""

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class ExportHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        target = Path(super().translate_path(path))
        # Next exports /en/passage/analects.14.28 as analects.14.28.html.
        html = target.with_name(f"{target.name}.html")
        return str(html if not target.is_file() and html.is_file() else target)


if __name__ == "__main__":
    output = Path(__file__).resolve().parents[1] / "out"
    if not (output / "index.html").is_file():
        raise SystemExit("Run npm run build before running the browser tests.")
    with ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), partial(ExportHandler, directory=output)) as server:
        server.serve_forever()
