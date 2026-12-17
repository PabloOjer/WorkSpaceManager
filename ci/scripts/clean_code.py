import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    cwd = Path(args.path)
    tools = Path(os.environ.get("CI_TOOLS_DIR", ".ci-tools"))
    lint = run(["npx", "--no-install", "eslint", "src", "--ext", "ts,tsx", "-f", "json"], cwd)
    errors = warnings = 0
    rules = {}
    try:
        for f in json.loads(lint.stdout):
            errors += f["errorCount"]
            warnings += f["warningCount"]
            for m in f["messages"]:
                rules[m.get("ruleId")] = rules.get(m.get("ruleId"), 0) + 1
    except json.JSONDecodeError:
        errors = -1
    liz = run([sys.executable, "-m", "lizard", "src", "-l", "typescript", "-l", "javascript", "--csv"], cwd)
    ccn_max, over = 0, 0
    for line in liz.stdout.splitlines():
        parts = line.split(",")
        if len(parts) > 1 and parts[1].strip('"').isdigit():
            value = int(parts[1].strip('"'))
            ccn_max = max(ccn_max, value)
            over += value > 15
    dup = None
    jscpd = tools / "node_modules" / ".bin" / "jscpd"
    if jscpd.exists():
        report = Path(args.out).parent / "jscpd"
        run([str(jscpd.resolve()), "src", "--silent", "--reporters", "json", "--output", str(report.resolve()), "--ignore", "**/*.test.*"], cwd)
        data = report / "jscpd-report.json"
        if data.exists():
            dup = json.loads(data.read_text())["statistics"]["total"]
    result = {"eslint": {"errors": errors, "warnings": warnings, "rules": rules}, "complexity": {"max": ccn_max, "functions_over_15": over}, "duplication": {"percent": round(dup["percentage"], 2), "clones": dup["clones"]} if dup else None}
    Path(args.out).write_text(json.dumps(result, indent=2))
    d = result["duplication"]["percent"] if result["duplication"] else "n/d"
    print(f"ESLint {warnings} avisos/{errors} errores, CCN máx {ccn_max}, duplicación {d} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
