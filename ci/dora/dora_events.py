import argparse
import sys
from datetime import datetime, timezone

from ghapi import Api


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("deploy-start")
    a.add_argument("--ref", required=True)
    a.add_argument("--environment", default="production")
    a.add_argument("--description", default="")
    b = sub.add_parser("deploy-status")
    b.add_argument("--id", required=True)
    b.add_argument("--state", required=True, choices=["in_progress", "success", "failure", "inactive"])
    b.add_argument("--description", default="")
    c = sub.add_parser("incident-open")
    c.add_argument("--title", required=True)
    c.add_argument("--deployment-id", default="")
    c.add_argument("--severity", default="sev2")
    c.add_argument("--alert-at", default="")
    d = sub.add_parser("incident-close")
    d.add_argument("--number", required=True)
    d.add_argument("--comment", default="Servicio restaurado")
    args = parser.parse_args()
    api = Api()
    if args.cmd == "deploy-start":
        dep = api.call("POST", "/deployments", {"ref": args.ref, "environment": args.environment, "description": args.description, "auto_merge": False, "required_contexts": []})
        api.call("POST", f"/deployments/{dep['id']}/statuses", {"state": "in_progress"})
        print(dep["id"])
    elif args.cmd == "deploy-status":
        api.call("POST", f"/deployments/{args.id}/statuses", {"state": args.state, "description": args.description})
    elif args.cmd == "incident-open":
        body = f"alert_at: {args.alert_at or stamp()}\ndeployment: {args.deployment_id}\nseverity: {args.severity}"
        issue = api.call("POST", "/issues", {"title": args.title, "body": body, "labels": ["incident", f"severity:{args.severity}"]})
        print(issue["number"])
    else:
        api.call("POST", f"/issues/{args.number}/comments", {"body": args.comment})
        api.call("PATCH", f"/issues/{args.number}", {"state": "closed"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
