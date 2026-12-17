import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path


def current_version(root):
    link = Path(root) / "current"
    if link.is_symlink():
        manifest = link.resolve() / "manifest.json"
        return json.loads(manifest.read_text())["version"] if manifest.exists() else None
    return None


def switch(root, release):
    link = Path(root) / "current"
    tmp = Path(root) / "current.tmp"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(os.path.abspath(release), tmp)
    os.replace(tmp, link)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy")
    d.add_argument("--root", required=True)
    d.add_argument("--package", required=True)
    d.add_argument("--version", required=True)
    d.add_argument("--omit-config", action="store_true")
    r = sub.add_parser("rollback")
    r.add_argument("--root", required=True)
    r.add_argument("--to", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    if args.cmd == "deploy":
        expected = Path(args.package + ".sha256").read_text().split()[0]
        actual = hashlib.sha256(Path(args.package).read_bytes()).hexdigest()
        if expected != actual:
            raise SystemExit("la suma sha256 del paquete no coincide")
        previous = current_version(root)
        release = root / "releases" / args.version
        if release.exists():
            shutil.rmtree(release)
        release.mkdir(parents=True)
        tmp = release.with_name(release.name + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        with tarfile.open(args.package) as tar:
            tar.extractall(tmp, filter="data")
        for item in (tmp / "build").iterdir():
            shutil.move(str(item), release / item.name)
        shutil.rmtree(tmp)
        if not args.omit_config:
            (release / "config.json").write_text(json.dumps({"apiUrl": "http://localhost:5000", "environment": "production"}))
        switch(root, release)
        print(json.dumps({"deployed": args.version, "previous": previous, "config_present": not args.omit_config}))
        return 0
    release = root / "releases" / args.to
    if not release.exists():
        raise SystemExit(f"no existe la versión {args.to}")
    switch(root, release)
    print(json.dumps({"rolled_back_to": args.to}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
