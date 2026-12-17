import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

DENY = re.compile(r"^(A?GPL|SSPL|BUSL|CPAL|OSL|EUPL|CC-BY-NC)", re.I)


def term_denied(term):
    term = term.strip().strip("()")
    return bool(DENY.match(term)) and not re.search(r"classpath|linking", term, re.I)


def expression_denied(expr):
    expr = expr.strip()
    if not expr:
        return False
    for alt in re.split(r"\s+OR\s+", expr.strip("()"), flags=re.I):
        if not any(term_denied(t) for t in re.split(r"\s+AND\s+", alt, flags=re.I)):
            return False
    return True


def node_components(base):
    lock = json.loads((base / "package-lock.json").read_text()).get("packages", {})
    out = []
    for key, meta in lock.items():
        if not key:
            continue
        name = key.split("node_modules/")[-1]
        version = meta.get("version", "")
        comp = {"type": "library", "bom-ref": f"pkg:npm/{name}@{version}", "name": name, "version": version, "purl": f"pkg:npm/{name}@{version}"}
        lic = meta.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        if lic:
            comp["licenses"] = [{"expression": lic}] if re.search(r"\s(OR|AND)\s", lic) else [{"license": {"id": lic}}]
        if meta.get("dev"):
            comp["scope"] = "excluded"
        out.append(comp)
    return out


def dotnet_components(base):
    seen = {}
    for proj in base.rglob("*.csproj"):
        for ref in ET.parse(proj).getroot().iter("PackageReference"):
            name, version = ref.get("Include"), ref.get("Version") or ""
            if name:
                seen[(name, version)] = {"type": "library", "bom-ref": f"pkg:nuget/{name}@{version}", "name": name, "version": version, "purl": f"pkg:nuget/{name}@{version}"}
    return list(seen.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--type", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    base = Path(args.path)
    comps = node_components(base) if args.type == "node-app" else dotnet_components(base)
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {"timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "tools": {"components": [{"type": "application", "name": "ci/scripts/sbom.py"}]}, "component": {"type": "application", "name": base.resolve().name}},
        "components": comps,
    }
    out = Path(args.out)
    out.write_text(json.dumps(bom, indent=1))
    restricted = []
    for c in comps:
        for item in c.get("licenses", []):
            expr = item.get("expression") or item.get("license", {}).get("id") or ""
            if expression_denied(expr):
                restricted.append({"component": f"{c['name']}@{c['version']}", "license": expr})
    summary = {"format": "CycloneDX 1.5", "components": len(comps), "without_license": len([c for c in comps if "licenses" not in c]), "restricted": restricted}
    out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2))
    print(f"CycloneDX 1.5, {len(comps)} componentes, {len(restricted)} con licencia restringida")
    return 1 if restricted else 0


if __name__ == "__main__":
    sys.exit(main())
