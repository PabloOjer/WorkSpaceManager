import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def show(ref, path):
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def node(base, head, path):
    old_pkg = json.loads(show(base, f"{path}package.json") or "{}")
    new_pkg = json.loads(show(head, f"{path}package.json") or "{}")
    old = {**old_pkg.get("dependencies", {}), **old_pkg.get("devDependencies", {})}
    new = {**new_pkg.get("dependencies", {}), **new_pkg.get("devDependencies", {})}
    added = {k: v for k, v in new.items() if k not in old}
    removed = sorted(k for k in old if k not in new)
    changed = {k: {"from": old[k], "to": new[k]} for k in new if k in old and old[k] != new[k]}
    old_lock = json.loads(show(base, f"{path}package-lock.json") or "{}").get("packages", {})
    new_lock = json.loads(show(head, f"{path}package-lock.json") or "{}").get("packages", {})
    ver = lambda lock: {k.split("node_modules/")[-1]: v.get("version") for k, v in lock.items() if k}
    ov, nv = ver(old_lock), ver(new_lock)
    return {
        "direct": {"added": added, "removed": removed, "changed": changed},
        "transitive_added": len([k for k in nv if k not in ov and k not in added]),
        "transitive_removed": len([k for k in ov if k not in nv and k not in removed]),
        "transitive_changed": len([k for k in nv if k in ov and ov[k] != nv[k] and k not in changed]),
        "added": {k: nv[k] for k in added if k in nv},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--type", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    path = args.path if args.path.endswith("/") else args.path + "/"
    if args.type == "node-app":
        result = node(args.base, args.head, path)
    else:
        files = subprocess.run(["git", "diff", "--name-only", f"{args.base}...{args.head}", "--", path], cwd=ROOT, capture_output=True, text=True).stdout.split()
        proj = [f for f in files if f.endswith((".csproj", ".props"))]
        result = {"direct": {"added": {}, "removed": [], "changed": {}}, "project_files_changed": proj, "transitive_added": 0, "transitive_removed": 0, "transitive_changed": 0, "added": {}}
    d = result["direct"]
    result["range"] = f"{args.base}..{args.head}"
    result["dependency_change_detected"] = bool(d["added"] or d["removed"] or d["changed"] or result["transitive_added"] or result["transitive_removed"] or result["transitive_changed"] or result.get("project_files_changed"))
    Path(args.out).write_text(json.dumps(result, indent=2))
    added = ", ".join(f"{k}@{v}" for k, v in d["added"].items()) or "ninguna"
    print(f"cambio de dependencias: {'sí' if result['dependency_change_detected'] else 'no'}; directas añadidas: {added}; transitivas nuevas: {result['transitive_added']}")


if __name__ == "__main__":
    main()
