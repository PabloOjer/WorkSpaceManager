import argparse
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dora"))
from ghapi import Api

HERE = Path(__file__).resolve().parent


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def log(message):
    print(f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} {message}", flush=True)


def probe(url):
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=5) as resp:
            return True, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return False, {"http": exc.code}
    except OSError as exc:
        return False, {"error": str(exc)}


def wait_healthy(url, seconds, interval):
    first_failure = None
    deadline = time.time() + seconds
    while True:
        ok, info = probe(url)
        if ok:
            log(f"sonda /health -> OK {info}")
            return True, first_failure
        first_failure = first_failure or stamp()
        log(f"sonda /health -> FALLO {info}")
        if time.time() >= deadline:
            return False, first_failure
        time.sleep(interval)


def local(*cmd):
    return subprocess.run([sys.executable, str(HERE / "deploy_local.py"), *cmd], capture_output=True, text=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="production")
    parser.add_argument("--root", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--sha", default="")
    parser.add_argument("--previous", default="")
    parser.add_argument("--omit-config", action="store_true")
    parser.add_argument("--verify-seconds", type=float, default=2)
    parser.add_argument("--interval", type=float, default=1)
    args = parser.parse_args()
    api = Api()
    dep = api.call("POST", "/deployments", {"ref": args.ref, "environment": args.env, "description": f"Despliegue {args.version}", "auto_merge": False, "required_contexts": []})
    api.call("POST", f"/deployments/{dep['id']}/statuses", {"state": "in_progress"})
    log(f"despliegue {dep['id']} iniciado ({args.version} -> {args.env})")
    cmd = ["deploy", "--root", args.root, "--package", args.package, "--version", args.version]
    if args.omit_config:
        cmd.append("--omit-config")
    proc = local(*cmd)
    print(proc.stdout.strip() or proc.stderr.strip())
    healthy, alert_at = wait_healthy(args.url, args.verify_seconds, args.interval) if proc.returncode == 0 else (False, stamp())
    if healthy:
        api.call("POST", f"/deployments/{dep['id']}/statuses", {"state": "success", "description": "Verificación posterior al despliegue correcta"})
        log(f"despliegue {dep['id']} correcto")
        return 0
    log("ALERTA: la verificación posterior al despliegue ha fallado")
    api.call("POST", f"/deployments/{dep['id']}/statuses", {"state": "failure", "description": "Verificación posterior fallida"})
    issue = api.call("POST", "/issues", {"title": f"Caída tras desplegar {args.version} en {args.env}", "body": f"alert_at: {alert_at}\ndeployment: {dep['id']}\nseverity: sev2", "labels": ["incident", "severity:sev2"]})
    log(f"incidente #{issue['number']} abierto")
    if not args.previous:
        print("No hay versión anterior a la que revertir")
        return 3
    print(local("rollback", "--root", args.root, "--to", args.previous).stdout.strip())
    restored, _ = wait_healthy(args.url, 30, 1)
    if restored:
        api.call("POST", f"/issues/{issue['number']}/comments", {"body": f"Servicio restaurado con la versión {args.previous}"})
        api.call("PATCH", f"/issues/{issue['number']}", {"state": "closed"})
        log(f"incidente #{issue['number']} cerrado")
    return 2


if __name__ == "__main__":
    sys.exit(main())
