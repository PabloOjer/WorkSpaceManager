import argparse
import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    return json.loads((ROOT / "ci" / "components.json").read_text())["components"]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def match(path, components):
    best, best_len = None, -1
    for comp in components:
        for pattern in comp["paths"]:
            if pattern.endswith("/"):
                hit = path.startswith(pattern)
            elif "*" in pattern:
                hit = "/" not in path and fnmatch.fnmatch(path, pattern)
            else:
                hit = path == pattern
            if hit and len(pattern) > best_len:
                best, best_len = comp, len(pattern)
    return best


def expand(direct, components):
    affected = set(direct)
    changed = True
    while changed:
        changed = False
        for comp in components:
            if comp["id"] not in affected and any(dep in affected for dep in comp["depends_on"]):
                affected.add(comp["id"])
                changed = True
    return affected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    components = load()
    by_id = {c["id"]: c for c in components}
    reasons, unowned = {}, []
    if args.all or not args.base:
        direct = {c["id"] for c in components}
        files = []
    else:
        files = [f for f in git("diff", "--name-only", f"{args.base}...{args.head}").splitlines() if f]
        direct = set()
        for f in files:
            comp = match(f, components)
            if comp is None:
                unowned.append(f)
                continue
            direct.add(comp["id"])
            reasons.setdefault(comp["id"], []).append(f)
        if any(by_id[c].get("affects_all") for c in direct):
            direct = {c["id"] for c in components}
    affected = expand(direct, components)
    dependents = sorted(affected - direct)
    matrix = {}
    for cid in sorted(affected):
        matrix.setdefault(by_id[cid]["type"], []).append({"id": cid, "type": by_id[cid]["type"]})
    result = {
        "base": args.base,
        "head": args.head,
        "changed_files": len(files),
        "direct": sorted(direct),
        "dependents": dependents,
        "affected": sorted(affected),
        "unowned_files": unowned,
        "matrix": matrix,
        "reasons": reasons,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            for kind in ("dotnet-service", "dotnet-lib", "node-app", "config"):
                key = kind.replace("-", "_")
                fh.write(f"{key}={json.dumps(matrix.get(kind, []))}\n")
            fh.write(f"dotnet={json.dumps(matrix.get('dotnet-service', []) + matrix.get('dotnet-lib', []))}\n")
            fh.write(f"affected={json.dumps(sorted(affected))}\n")


if __name__ == "__main__":
    sys.exit(main())
