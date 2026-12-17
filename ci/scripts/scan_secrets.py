import argparse
import json
import subprocess
import sys
from pathlib import Path

from detect_secrets.core.scan import scan_line
from detect_secrets.settings import transient_settings

ROOT = Path(__file__).resolve().parents[2]
SKIP_SUFFIX = (".lock", ".png", ".jpg", ".svg", ".pdf", ".pptx", ".ico", ".woff", ".woff2")
SKIP_NAMES = ("package-lock.json", "yarn.lock")
SKIP_DIRS = ("workspace_manager_slides/", "ci/config/")
CONFIG = {"plugins_used": [{"name": "KeywordDetector"}, {"name": "PrivateKeyDetector"}, {"name": "AWSKeyDetector"}, {"name": "GitHubTokenDetector"}, {"name": "JwtTokenDetector"}], "filters_used": []}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def added_lines(commit):
    files = {}
    current = None
    for line in git("show", "--format=", "--unified=0", commit).splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++") and current:
            files.setdefault(current, []).append(line[1:])
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--out", default="ci-out/secrets.json")
    args = parser.parse_args()
    baseline = {tuple(x) for x in json.loads((ROOT / "ci/config/secrets.baseline.json").read_text()).get("accepted", [])} if (ROOT / "ci/config/secrets.baseline.json").exists() else set()
    rng = f"{args.base}..{args.head}" if args.base else args.head
    commits = git("rev-list", "--reverse", rng).split()
    findings = []
    with transient_settings(CONFIG):
        for commit in commits:
            for path, lines in added_lines(commit).items():
                if path.endswith(SKIP_SUFFIX) or path.split("/")[-1] in SKIP_NAMES or path.startswith(SKIP_DIRS):
                    continue
                for line in lines:
                    for secret in scan_line(line):
                        findings.append({"file": path, "type": secret.type, "hash": secret.secret_hash, "commit": commit[:10]})
    unique = {(f["file"], f["type"], f["hash"]) for f in findings}
    accepted = [f for f in findings if (f["file"], f["type"], f["hash"]) in baseline]
    new = [f for f in findings if (f["file"], f["type"], f["hash"]) not in baseline]
    result = {"commits_scanned": len(commits), "range": rng if args.base else f"all..{args.head}", "findings_total": len(findings), "findings_accepted_in_baseline": len(accepted), "findings_new": len(new), "unique": sorted(map(list, unique)), "new": new}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k not in ("unique", "new")}, indent=2))
    for f in new:
        print(f"NUEVO SECRETO: {f['file']} [{f['type']}] commit {f['commit']}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
