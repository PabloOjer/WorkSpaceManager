import argparse
import json
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = subprocess.run(["git", "log", f"{args.base}..{args.head}", "--numstat", "--format=", "--", args.path], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    added, removed, touches = defaultdict(int), defaultdict(int), defaultdict(int)
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] == "-":
            continue
        a, r, f = int(parts[0]), int(parts[1]), parts[2]
        if f.endswith("package-lock.json"):
            continue
        added[f] += a
        removed[f] += r
        touches[f] += 1
    files = sorted(added, key=lambda f: added[f] + removed[f], reverse=True)
    total_a, total_r = sum(added.values()), sum(removed.values())
    tracked = subprocess.run(["git", "ls-tree", "-r", "--name-only", args.head, "--", args.path], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    size = 0
    for f in tracked:
        if f.endswith("package-lock.json"):
            continue
        try:
            size += len((ROOT / f).read_text(errors="ignore").splitlines())
        except OSError:
            pass
    result = {
        "range": f"{args.base}..{args.head}",
        "files_changed": len(files),
        "lines_added": total_a,
        "lines_removed": total_r,
        "percent_of_component": round(100 * (total_a + total_r) / size, 1) if size else None,
        "hotspots": [{"file": f, "added": added[f], "removed": removed[f], "commits": touches[f]} for f in files[: args.top]],
    }
    Path(args.out).write_text(json.dumps(result, indent=2))
    print(f"+{total_a}/-{total_r} líneas en {len(files)} ficheros ({result['percent_of_component']} % del componente)")


if __name__ == "__main__":
    main()
