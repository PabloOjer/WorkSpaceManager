import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    rules = os.environ.get("SEMGREP_RULES")
    if rules and Path(rules).exists():
        configs = [f"{rules}/{d}" for d in ("typescript", "javascript", "csharp", "generic/secrets") if Path(rules, d).exists()]
    else:
        configs = ["p/owasp-top-ten", "p/typescript", "p/csharp", "p/secrets"]
    cmd = ["semgrep", "scan", "--json", "--quiet", "--metrics=off", "--disable-version-check", "--output", args.out + ".raw", *[x for c in configs for x in ("--config", c)], args.path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    raw = Path(args.out + ".raw")
    if not raw.exists():
        print(proc.stderr[-800:])
        return 2
    results = json.loads(raw.read_text()).get("results", [])
    counts = {"ERROR": 0, "WARNING": 0, "INFO": 0}
    for r in results:
        counts[r["extra"]["severity"]] = counts.get(r["extra"]["severity"], 0) + 1
    findings = [{"rule": r["check_id"], "file": r["path"], "line": r["start"]["line"], "severity": r["extra"]["severity"], "message": r["extra"]["message"][:200]} for r in results]
    Path(args.out).write_text(json.dumps({"counts": counts, "findings": findings}, indent=2))
    print(f"{counts['ERROR']} errores, {counts['WARNING']} avisos, {counts['INFO']} informativos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
