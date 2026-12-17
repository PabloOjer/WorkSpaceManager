import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def component(cid):
    for c in json.loads((ROOT / "ci" / "components.json").read_text())["components"]:
        if c["id"] == cid:
            return c
    raise SystemExit(f"componente desconocido: {cid}")


def last_tag(cid):
    tags = [t for t in git("tag", "--list", f"{cid}-v*", "--merged", "HEAD").splitlines() if re.fullmatch(rf"{re.escape(cid)}-v\d+\.\d+\.\d+", t)]
    tags.sort(key=lambda t: tuple(int(x) for x in t.rsplit("-v", 1)[1].split(".")))
    return tags[-1] if tags else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--component", required=True)
    parser.add_argument("--initial", default="1.0.0")
    args = parser.parse_args()
    comp = component(args.component)
    tag = last_tag(args.component)
    paths = comp["paths"]
    rng = f"{tag}..HEAD" if tag else "HEAD"
    log = git("log", rng, "--no-merges", "--format=%s%x1f%b%x1e", "--", *paths)
    subjects, bump = [], None
    for entry in [e for e in log.split("\x1e") if e.strip()]:
        subject, _, body = entry.strip().partition("\x1f")
        subjects.append(subject)
        if re.match(r"^\w+(\([^)]*\))?!:", subject) or "BREAKING CHANGE" in body:
            bump = "major"
        elif subject.startswith("feat") and bump != "major":
            bump = "minor"
        elif bump is None:
            bump = "patch"
    if tag is None:
        version, bump = args.initial, "inicial"
    else:
        major, minor, patch = (int(x) for x in tag.rsplit("-v", 1)[1].split("."))
        bump = bump or "patch"
        if bump == "major":
            major, minor, patch = major + 1, 0, 0
        elif bump == "minor":
            minor, patch = minor + 1, 0
        else:
            patch += 1
        version = f"{major}.{minor}.{patch}"
    print(json.dumps({"component": args.component, "previous_tag": tag, "bump": bump, "version": version, "tag": f"{args.component}-v{version}", "changes": subjects}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
