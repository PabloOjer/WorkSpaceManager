import argparse
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"deployments": [], "statuses": {}, "issues": [], "comments": {}, "seq": {"deployment": 0, "issue": 0, "status": 0}}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1))

    def next(self, kind):
        self.data["seq"][kind] += 1
        return self.data["seq"][kind]


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def reply(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def route(self, method):
            path, _, query = self.path.partition("?")
            params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            m = re.match(r"^/repos/[^/]+/[^/]+(/.*)$", path)
            if not m:
                return self.reply(404, {"message": "no encontrado"})
            sub = m.group(1)
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else {}
            d = store.data
            with store.lock:
                if sub == "/deployments" and method == "POST":
                    dep = {"id": store.next("deployment"), "sha": body.get("sha") or body["ref"], "ref": body["ref"], "environment": body.get("environment", "production"), "description": body.get("description", ""), "created_at": stamp()}
                    d["deployments"].append(dep)
                    d["statuses"][str(dep["id"])] = []
                    store.save()
                    return self.reply(201, dep)
                if sub == "/deployments" and method == "GET":
                    items = [x for x in d["deployments"] if "environment" not in params or x["environment"] == params["environment"]]
                    return self.reply(200, list(reversed(items)))
                m2 = re.match(r"^/deployments/(\d+)/statuses$", sub)
                if m2 and method == "POST":
                    st = {"id": store.next("status"), "state": body["state"], "description": body.get("description", ""), "created_at": stamp()}
                    d["statuses"].setdefault(m2.group(1), []).insert(0, st)
                    store.save()
                    return self.reply(201, st)
                if m2 and method == "GET":
                    return self.reply(200, d["statuses"].get(m2.group(1), []))
                if sub == "/issues" and method == "POST":
                    issue = {"number": store.next("issue"), "title": body["title"], "body": body.get("body", ""), "state": "open", "labels": [{"name": n} for n in body.get("labels", [])], "created_at": stamp(), "closed_at": None}
                    d["issues"].append(issue)
                    store.save()
                    return self.reply(201, issue)
                if sub == "/issues" and method == "GET":
                    items = d["issues"]
                    if params.get("state", "open") != "all":
                        items = [i for i in items if i["state"] == params.get("state", "open")]
                    if "labels" in params:
                        want = set(params["labels"].split(","))
                        items = [i for i in items if want <= {l["name"] for l in i["labels"]}]
                    return self.reply(200, items)
                m3 = re.match(r"^/issues/(\d+)$", sub)
                if m3 and method == "PATCH":
                    issue = next(i for i in d["issues"] if i["number"] == int(m3.group(1)))
                    issue.update({k: v for k, v in body.items() if k in ("title", "body", "state")})
                    if body.get("state") == "closed" and not issue["closed_at"]:
                        issue["closed_at"] = stamp()
                    store.save()
                    return self.reply(200, issue)
                m4 = re.match(r"^/issues/(\d+)/comments$", sub)
                if m4 and method == "POST":
                    c = {"body": body["body"], "created_at": stamp()}
                    d["comments"].setdefault(m4.group(1), []).append(c)
                    store.save()
                    return self.reply(201, c)
            return self.reply(404, {"message": "no encontrado"})

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def do_PATCH(self):
            self.route("PATCH")

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--data", default="ci-out/mock-github.json")
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Store(args.data))).serve_forever()


if __name__ == "__main__":
    main()
