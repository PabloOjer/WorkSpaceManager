import argparse
import json


def load(path):
    data = json.load(open(path))
    return {f"{c['name']}@{c.get('version')}": c for c in data.get("components", [])}


def lic(c):
    out = []
    for item in c.get("licenses", []):
        out.append(item.get("expression") or item.get("license", {}).get("id") or item.get("license", {}).get("name") or "")
    return " ".join(x for x in out if x) or "desconocida"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("old")
    parser.add_argument("new")
    args = parser.parse_args()
    old, new = load(args.old), load(args.new)
    result = {
        "components_before": len(old),
        "components_after": len(new),
        "added": [{"component": k, "license": lic(new[k])} for k in sorted(new) if k not in old],
        "removed": [{"component": k, "license": lic(old[k])} for k in sorted(old) if k not in new],
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
