import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "ci" / "scripts"
PY = sys.executable


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Pipeline:
    def __init__(self, args, comp):
        self.args = args
        self.comp = comp
        self.path = comp["paths"][0]
        self.cwd = ROOT / self.path
        self.out = Path(args.out).resolve() / comp["id"]
        self.out.mkdir(parents=True, exist_ok=True)
        self.dist = Path(args.out).resolve() / "dist"
        self.metrics = {}
        self.results = []
        self.base = args.base or self.default_base()
        self.isolate = args.isolate

    def default_base(self):
        tags = subprocess.run(["git", "tag", "--list", f"{self.comp['id']}-v*", "--sort=-v:refname"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        if tags:
            return tags[0]
        return subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.split()[0]

    def run(self, cmd, fh, cwd=None, env=None, shell=False):
        proc = subprocess.run(cmd, cwd=cwd or self.cwd, capture_output=True, text=True, env={**os.environ, **(env or {})}, shell=shell)
        fh.write(proc.stdout + proc.stderr)
        return proc.returncode == 0

    def stage(self, name, fn):
        only = self.args.only
        if only and name not in only:
            return
        print(f"[{name}] inicio", flush=True)
        start = time.time()
        with open(self.out / f"{name}.log", "w") as fh:
            try:
                status, detail = fn(fh)
            except Exception as exc:
                status, detail = "FALLIDA", f"excepción: {exc}"
        elapsed = time.time() - start
        self.results.append({"stage": name, "status": status, "seconds": round(elapsed, 1), "detail": detail})
        print(f"[{name}] {status} ({elapsed:.1f} s)" + (f" - {detail}" if detail else ""), flush=True)

    def ok(self, passed, detail=""):
        return ("CORRECTA" if passed else "FALLIDA"), detail

    def secretos(self, fh):
        out = self.out / "secrets.json"
        passed = self.run([PY, str(SCRIPTS / "scan_secrets.py"), "--base", self.base, "--head", "HEAD", "--out", str(out)], fh, cwd=ROOT)
        data = json.loads(out.read_text())
        self.metrics["secrets_new"] = data["findings_new"]
        return self.ok(passed, f"{data['commits_scanned']} commits, {data['findings_new']} secretos nuevos, {data['findings_accepted_in_baseline']} en línea base")

    def instalacion(self, fh):
        return self.ok(self.run(["npm", "ci", "--no-audit", "--no-fund"], fh))

    def compilacion(self, fh):
        return self.ok(self.run(["npm", "run", "build"], fh, env={"CI": "false", "DISABLE_ESLINT_PLUGIN": "true"}))

    def pruebas_unitarias(self, fh):
        cov = self.out / "coverage"
        cmd = ["npx", "--no-install", "react-scripts", "test", "--watchAll=false", "--coverage", "--coverageReporters=json-summary", f"--coverageDirectory={cov}", "--collectCoverageFrom=src/**/*.{ts,tsx}", "--collectCoverageFrom=!src/index.tsx", "--testPathIgnorePatterns", "integration"]
        if self.isolate:
            if os.getenv("RUNNER_ENVIRONMENT") == "github-hosted":
                cmd = ["sudo", "-n", "unshare", "--net", "--setgid", str(os.getgid()), "--setuid", str(os.getuid()), "env", "CI=true", f"HOME={Path.home()}", f"PATH={os.environ['PATH']}", *cmd]
            else:
                cmd = ["unshare", "-rn", *cmd]
        passed = self.run(cmd, fh, env={"CI": "true"})
        summary = cov / "coverage-summary.json"
        if summary.exists():
            self.metrics["coverage_lines"] = json.loads(summary.read_text())["total"]["lines"]["pct"]
        return self.ok(passed, f"cobertura de líneas {self.metrics.get('coverage_lines', 'n/d')} %, sin red: {'sí' if self.isolate else 'no'}")

    def pruebas_integracion(self, fh):
        return self.ok(self.run(["npx", "--no-install", "react-scripts", "test", "--watchAll=false", "--testPathPattern", "integration"], fh, env={"CI": "true"}))

    def sast(self, fh):
        out = self.out / "sast.json"
        passed = self.run([PY, str(SCRIPTS / "sast.py"), "--path", self.path, "--out", str(out)], fh, cwd=ROOT)
        if out.exists():
            self.metrics["sast"] = json.loads(out.read_text())["counts"]
            c = self.metrics["sast"]
            return self.ok(passed, f"{c['ERROR']} errores, {c['WARNING']} avisos, {c['INFO']} informativos")
        return "FALLIDA", "semgrep no produjo resultados"

    def clean_code(self, fh):
        out = self.out / "clean-code.json"
        passed = self.run([PY, str(SCRIPTS / "clean_code.py"), "--path", str(self.cwd), "--out", str(out)], fh, cwd=ROOT)
        data = json.loads(out.read_text())
        self.metrics["clean_code"] = data
        d = data["duplication"]["percent"] if data["duplication"] else "n/d"
        return self.ok(passed, f"ESLint {data['eslint']['warnings']} avisos/{data['eslint']['errors']} errores, CCN máx {data['complexity']['max']}, duplicación {d} %")

    def sbom_licencias(self, fh):
        out = self.out / "sbom.cdx.json"
        passed = self.run([PY, str(SCRIPTS / "sbom.py"), "--path", str(self.cwd), "--type", self.comp["type"], "--out", str(out)], fh, cwd=ROOT)
        s = json.loads(out.with_suffix(".summary.json").read_text())
        self.metrics["licenses_restricted"] = len(s["restricted"])
        return self.ok(passed, f"CycloneDX 1.5, {s['components']} componentes, {len(s['restricted'])} con licencia restringida")

    def dependencias_sca(self, fh):
        proc = subprocess.run(["npm", "audit", "--omit=dev", "--json"], cwd=self.cwd, capture_output=True, text=True)
        (self.out / "npm-audit.json").write_text(proc.stdout)
        fh.write(proc.stdout[:2000])
        data = json.loads(proc.stdout)
        v = data.get("metadata", {}).get("vulnerabilities", {})
        critical = sorted(k for k, x in data.get("vulnerabilities", {}).items() if x.get("severity") == "critical")
        self.metrics["audit"] = {"critical": v.get("critical", 0), "high": v.get("high", 0), "moderate": v.get("moderate", 0), "critical_packages": critical}
        return "CORRECTA", f"vulnerabilidades en producción: {v.get('critical', 0)} críticas, {v.get('high', 0)} altas, {v.get('moderate', 0)} moderadas"

    def cambios_dependencias(self, fh):
        out = self.out / "dependency-changes.json"
        self.run([PY, str(SCRIPTS / "dependency_changes.py"), "--path", self.path, "--type", self.comp["type"], "--base", self.base, "--head", "HEAD", "--out", str(out)], fh, cwd=ROOT)
        data = json.loads(out.read_text())
        added = ", ".join(f"{k}@{v}" for k, v in data["direct"]["added"].items()) or "ninguna"
        return "CORRECTA", f"cambio de dependencias: {'sí' if data['dependency_change_detected'] else 'no'}; directas añadidas: {added}; transitivas nuevas: {data['transitive_added']}"

    def churn(self, fh):
        out = self.out / "churn.json"
        passed = self.run([PY, str(SCRIPTS / "churn.py"), "--path", self.path, "--base", self.base, "--head", "HEAD", "--out", str(out)], fh, cwd=ROOT)
        data = json.loads(out.read_text())
        return self.ok(passed, f"+{data['lines_added']}/-{data['lines_removed']} líneas en {data['files_changed']} ficheros ({data['percent_of_component']} % del componente)")

    def load_metrics(self):
        m = self.metrics
        for key, rel, fn in (
            ("clean_code", "clean-code.json", None),
            ("sast", "sast.json", lambda d: d["counts"]),
            ("audit_file", "npm-audit.json", None),
        ):
            p = self.out / rel
            if key not in m and p.exists() and fn:
                m[key] = fn(json.loads(p.read_text()))
        if "clean_code" not in m and (self.out / "clean-code.json").exists():
            m["clean_code"] = json.loads((self.out / "clean-code.json").read_text())
        cov = self.out / "coverage" / "coverage-summary.json"
        if "coverage_lines" not in m and cov.exists():
            m["coverage_lines"] = json.loads(cov.read_text())["total"]["lines"]["pct"]
        if "audit" not in m and (self.out / "npm-audit.json").exists():
            data = json.loads((self.out / "npm-audit.json").read_text())
            v = data.get("metadata", {}).get("vulnerabilities", {})
            m["audit"] = {"critical": v.get("critical", 0), "critical_packages": sorted(k for k, x in data.get("vulnerabilities", {}).items() if x.get("severity") == "critical")}
        if "licenses_restricted" not in m and (self.out / "sbom.cdx.summary.json").exists():
            m["licenses_restricted"] = len(json.loads((self.out / "sbom.cdx.summary.json").read_text())["restricted"])
        if "secrets_new" not in m and (self.out / "secrets.json").exists():
            m["secrets_new"] = json.loads((self.out / "secrets.json").read_text())["findings_new"]

    def puertas_calidad(self, fh):
        self.load_metrics()
        g = json.loads((ROOT / "ci/config/quality-gates.json").read_text())
        m = self.metrics
        problems = []
        if m.get("secrets_new", 0) > 0:
            problems.append("secretos nuevos")
        cc = m.get("clean_code")
        if cc:
            if cc["eslint"]["errors"] > g["eslint_errors_max"]:
                problems.append("errores de ESLint")
            if cc["eslint"]["warnings"] > g["eslint_warnings_max"]:
                problems.append("avisos de ESLint por encima de la línea base")
            if cc["duplication"] and cc["duplication"]["percent"] > g["duplication_percent_max"]:
                problems.append("duplicación superior al umbral")
            if cc["complexity"]["functions_over_15"] > g["ccn_functions_over_15_max"]:
                problems.append("funciones con complejidad ciclomática > 15")
        if self.comp["type"] == "node-app" and "coverage_lines" not in m:
            problems.append("cobertura no disponible")
        if "coverage_lines" in m and m["coverage_lines"] < g["coverage_lines_min_percent"]:
            problems.append(f"cobertura {m['coverage_lines']} % < {g['coverage_lines_min_percent']} %")
        if "sast" in m:
            if m["sast"]["ERROR"] > g["semgrep_error_max"]:
                problems.append("hallazgos SAST de severidad alta")
            if m["sast"]["WARNING"] > g["semgrep_warning_max"]:
                problems.append("avisos SAST por encima del umbral")
        if "audit" in m:
            unaccepted = [p for p in m["audit"]["critical_packages"] if p not in g["audit_accepted_critical"]]
            if unaccepted:
                problems.append("vulnerabilidades críticas no aceptadas: " + ", ".join(unaccepted))
        if m.get("licenses_restricted", 0) > 0:
            problems.append("licencias restringidas")
        for p in problems:
            fh.write(p + "\n")
        return self.ok(not problems, "; ".join(problems) if problems else "todas las puertas superadas")

    def empaquetado(self, fh):
        if any(r["status"] == "FALLIDA" for r in self.results):
            return "NO EJECUTADA", ""
        self.dist.mkdir(parents=True, exist_ok=True)
        version = self.args.version
        pkg = self.dist / f"{self.comp['id']}-{version}.tgz"
        manifest = {"component": self.comp["id"], "version": version, "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "built_at": now()}
        (self.cwd / "build" / "manifest.json").write_text(json.dumps(manifest))
        with tarfile.open(pkg, "w:gz") as tar:
            tar.add(self.cwd / "build", arcname="build")
        digest = hashlib.sha256(pkg.read_bytes()).hexdigest()
        Path(str(pkg) + ".sha256").write_text(f"{digest}  {pkg.name}\n")
        (self.cwd / "build" / "manifest.json").unlink()
        return "CORRECTA", f"{pkg.name} sha256:{digest[:12]}"

    def estatico(self, fh):
        return "CORRECTA", "componente sin compilación"

    def dotnet(self, name):
        def fn(fh):
            if shutil.which("dotnet") is None:
                return "OMITIDA", "SDK de .NET no disponible en este entorno"
            filt = {"compilacion": None, "pruebas_unitarias": "Category=Unit", "pruebas_integracion": "Category=Integration"}[name]
            cmd = ["dotnet", "build", "--nologo"] if filt is None else ["dotnet", "test", "--nologo", "--filter", filt]
            return self.ok(self.run(cmd, fh))
        return fn

    def execute(self):
        t = self.comp["type"]
        self.stage("secretos", self.secretos)
        if t == "node-app":
            for name in ("instalacion", "compilacion", "pruebas_unitarias", "pruebas_integracion"):
                self.stage(name, getattr(self, name))
            self.stage("analisis_codigo_sast", self.sast)
            self.stage("clean_code", self.clean_code)
            self.stage("sbom_licencias", self.sbom_licencias)
            self.stage("dependencias_sca", self.dependencias_sca)
        elif t in ("dotnet-service", "dotnet-lib"):
            for name in ("compilacion", "pruebas_unitarias", "pruebas_integracion"):
                self.stage(name, self.dotnet(name))
            self.stage("analisis_codigo_sast", self.sast)
            self.stage("sbom_licencias", self.sbom_licencias)
        else:
            self.stage("verificacion", self.estatico)
        self.stage("cambios_dependencias", self.cambios_dependencias)
        self.stage("churn", self.churn)
        self.stage("puertas_calidad", self.puertas_calidad)
        if self.args.package and t == "node-app":
            self.stage("empaquetado", self.empaquetado)
        failed = any(r["status"] == "FALLIDA" for r in self.results)
        report = {"component": self.comp["id"], "type": t, "base": self.base, "head": "HEAD", "version": self.args.version, "started_at": now(), "stages": self.results, "metrics": self.metrics, "result": "FALLIDA" if failed else "CORRECTA", "finished_at": now()}
        (self.out / "report.json").write_text(json.dumps(report, indent=2))
        print(f"RESULTADO {self.comp['id']}: {report['result']}")
        return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--component", required=True)
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--version", default="0.0.0")
    parser.add_argument("--out", default="ci-out")
    parser.add_argument("--isolate", action="store_true")
    parser.add_argument("--package", action="store_true")
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    comps = json.loads((ROOT / "ci" / "components.json").read_text())["components"]
    comp = next((c for c in comps if c["id"] == args.component), None)
    if comp is None:
        raise SystemExit(f"componente desconocido: {args.component}")
    return Pipeline(args, comp).execute()


if __name__ == "__main__":
    sys.exit(main())
