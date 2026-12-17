import argparse
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dora"))
from ghapi import Api


def healthy(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--wait", type=float, default=10)
    parser.add_argument("--title", default="Servicio no disponible")
    args = parser.parse_args()
    ok = False
    for attempt in range(args.retries + 1):
        ok = healthy(args.url)
        if ok:
            break
        if attempt < args.retries:
            time.sleep(args.wait)
    api = Api()
    open_incidents = [i for i in api.call("GET", "/issues?state=open&labels=incident") if i["title"] == args.title]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if not ok and not open_incidents:
        api.call("POST", "/issues", {"title": args.title, "body": f"alert_at: {now}\ndeployment: \nseverity: sev2", "labels": ["incident", "severity:sev2"]})
        print("incidente abierto")
        return 1
    if ok and open_incidents:
        for issue in open_incidents:
            api.call("POST", f"/issues/{issue['number']}/comments", {"body": "Servicio restaurado"})
            api.call("PATCH", f"/issues/{issue['number']}", {"state": "closed"})
        print("incidente cerrado")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
