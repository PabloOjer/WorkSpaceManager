import argparse
import json
import re
import statistics
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ghapi import Api

ROOT = Path(__file__).resolve().parents[2]


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def git(*args):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def resolve(ref):
    return git("rev-parse", f"{ref}^{{commit}}")


def first_commit_times(prev, tip):
    times = []
    for sha in git("rev-list", "--first-parent", "--reverse", f"{prev}..{tip}").split():
        parents = git("rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) > 1:
            branch = git("rev-list", "--reverse", f"{parents[0]}..{parents[1]}").split()
            first = branch[0] if branch else sha
        else:
            first = sha
        times.append(ts(git("show", "-s", "--format=%aI", first)))
    return times


def fmt(seconds):
    if seconds is None:
        return "n/d"
    if seconds < 60:
        return f"{seconds:.1f} s"
    return f"{int(seconds // 60)} min {int(seconds % 60)} s"


def level(kind, value):
    if value is None:
        return "n/d"
    if kind == "freq":
        return "Élite" if value >= 1 else "Alta" if value >= 1 / 7 else "Media" if value >= 1 / 30 else "Baja"
    if kind == "lead":
        return "Élite" if value < 3600 else "Alta" if value < 604800 else "Media" if value < 2592000 else "Baja"
    if kind == "cfr":
        return "Élite" if value <= 0.05 else "Alta" if value <= 0.15 else "Media" if value <= 0.30 else "Baja"
    return "Élite" if value < 3600 else "Alta" if value < 86400 else "Media" if value < 604800 else "Baja"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="production")
    parser.add_argument("--days", type=float, default=30)
    parser.add_argument("--baseline-ref", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md")
    args = parser.parse_args()
    api = Api()
    since = datetime.now(timezone.utc) - timedelta(days=args.days)
    deployments = [d for d in api.paged(f"/deployments?environment={args.env}") if ts(d["created_at"]) >= since]
    deployments.sort(key=lambda d: d["created_at"])
    issues = api.paged("/issues?state=all&labels=incident")
    linked = {}
    for issue in issues:
        m = re.search(r"deployment:\s*(\d+)", issue.get("body") or "")
        if m:
            linked.setdefault(int(m.group(1)), []).append(issue)
    final = []
    for d in deployments:
        statuses = api.call("GET", f"/deployments/{d['id']}/statuses")
        state = next((s["state"] for s in statuses if s["state"] != "inactive"), "pending")
        success_at = next((s["created_at"] for s in statuses if s["state"] == "success"), None)
        final.append({**d, "state": state, "success_at": success_at})
    done = [d for d in final if d["state"] in ("success", "failure")]
    ok = [d for d in done if d["state"] == "success"]
    failed = [d for d in done if d["state"] == "failure" or d["id"] in linked]
    span = (ts(ok[-1]["success_at"]) - ts(ok[0]["success_at"])).total_seconds() if len(ok) > 1 else 0
    lead = []
    prev = args.baseline_ref
    for d in ok:
        tip = resolve(d["sha"]) or resolve(d["ref"])
        if prev and tip:
            done_at = ts(d["success_at"])
            lead.extend((done_at - t).total_seconds() for t in first_commit_times(prev, tip))
        prev = tip or prev
    mttr = []
    open_incidents = 0
    for issue in issues:
        if issue["state"] != "closed" or not issue.get("closed_at"):
            open_incidents += 1
            continue
        m = re.search(r"alert_at:\s*(\S+)", issue.get("body") or "")
        start = ts(m.group(1)) if m else ts(issue["created_at"])
        mttr.append((ts(issue["closed_at"]) - start).total_seconds())
    per_day = len(ok) / args.days if args.days else 0
    cfr = len(failed) / len(done) if done else None
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": args.env,
        "window_days": args.days,
        "deployment_frequency": {"successful_deployments": len(ok), "window_days": args.days, "per_week": round(per_day * 7, 1), "per_day": round(per_day, 2), "first_to_last_seconds": round(span)},
        "lead_time_for_changes": {"changes": len(lead), "median_seconds": round(statistics.median(lead), 1) if lead else None, "mean_seconds": round(statistics.mean(lead), 1) if lead else None},
        "change_failure_rate": {"deployments": len(done), "failed": len(failed), "rate": round(cfr, 3) if cfr is not None else None, "failed_ids": [d["id"] for d in failed]},
        "mean_time_to_recovery": {"incidents_closed": len(mttr), "incidents_open": open_incidents, "mean_seconds": round(statistics.mean(mttr), 2) if mttr else None},
    }
    result["indicative_level"] = {"frecuencia": level("freq", per_day), "plazo_entrega": level("lead", statistics.median(lead) if lead else None), "tasa_fallo": level("cfr", cfr), "mttr": level("mttr", statistics.mean(mttr) if mttr else None)}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2))
    days = f"{args.days:g}"
    md = [
        f"## Métricas DORA ({args.env}, ventana de {days} días)",
        "",
        "| Métrica | Valor | Nivel indicativo |",
        "|---|---|---|",
        f"| Frecuencia de despliegue | {len(ok)} correctos ({per_day * 7:.1f} por semana) | {result['indicative_level']['frecuencia']} |",
        f"| Plazo de entrega de cambios (mediana) | {fmt(result['lead_time_for_changes']['median_seconds'])} sobre {len(lead)} cambios | {result['indicative_level']['plazo_entrega']} |",
        f"| Tasa de fallo de cambios | {len(failed)} de {len(done)} ({(cfr or 0) * 100:.1f} %) | {result['indicative_level']['tasa_fallo']} |",
        f"| Tiempo medio de recuperación | {fmt(result['mean_time_to_recovery']['mean_seconds'])} sobre {len(mttr)} incidentes | {result['indicative_level']['mttr']} |",
    ]
    text = "\n".join(md)
    if args.md:
        Path(args.md).write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
