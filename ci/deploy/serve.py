import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def make_handler(root):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def send(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            current = Path(root) / "current"
            if self.path == "/health":
                manifest = current / "manifest.json"
                ok = (current / "index.html").exists() and (current / "config.json").exists()
                version = json.loads(manifest.read_text())["version"] if manifest.exists() else None
                payload = {"status": "healthy" if ok else "unhealthy", "version": version}
                return self.send(200 if ok else 503, json.dumps(payload).encode())
            rel = self.path.split("?")[0].lstrip("/") or "index.html"
            target = (current / rel).resolve()
            if not str(target).startswith(str(current.resolve())) or not target.is_file():
                target = current / "index.html"
            if not target.exists():
                return self.send(503, b"{}")
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            self.send(200, target.read_bytes(), ctype)

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.root)).serve_forever()


if __name__ == "__main__":
    main()
