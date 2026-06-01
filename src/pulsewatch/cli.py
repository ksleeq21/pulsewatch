from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from .client import ApiClient
from .config import load_config
from .server import serve
from .service import PulsewatchService
from .storage import SQLiteStore


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    json_output = False
    if "--json" in argv:
        json_output = True
        argv = [item for item in argv if item != "--json"]

    parser = argparse.ArgumentParser(prog="pulsewatch")
    parser.add_argument("--server-url", default="http://127.0.0.1:8080")
    parser.add_argument("--api-token")
    parser.add_argument("--json", action="store_true", dest="json_output")
    sub = parser.add_subparsers(dest="resource", required=True)

    server_parser = sub.add_parser("server")
    server_sub = server_parser.add_subparsers(dest="server_cmd", required=True)
    server_start = server_sub.add_parser("start")
    server_start.add_argument("--host")
    server_start.add_argument("--port", type=int)
    server_start.add_argument("--db-path")

    monitors = sub.add_parser("monitors")
    monitor_sub = monitors.add_subparsers(dest="monitor_cmd", required=True)
    monitor_sub.add_parser("list")
    get_p = monitor_sub.add_parser("get")
    get_p.add_argument("id")
    create_p = monitor_sub.add_parser("create")
    create_p.add_argument("--file", required=True)
    curl_p = monitor_sub.add_parser("create-from-curl")
    curl_p.add_argument("--name", required=True)
    curl_p.add_argument("--owner", action="append", required=True)
    curl_p.add_argument("curl", nargs=argparse.REMAINDER)
    update_p = monitor_sub.add_parser("update")
    update_p.add_argument("id")
    update_p.add_argument("--file", required=True)
    delete_p = monitor_sub.add_parser("delete")
    delete_p.add_argument("id")
    enable_p = monitor_sub.add_parser("enable")
    enable_p.add_argument("id")
    disable_p = monitor_sub.add_parser("disable")
    disable_p.add_argument("id")
    run_p = monitor_sub.add_parser("run")
    run_p.add_argument("id")
    results_p = monitor_sub.add_parser("results")
    results_p.add_argument("id")
    results_p.add_argument("--limit", type=int, default=10)

    incidents = sub.add_parser("incidents")
    incident_sub = incidents.add_subparsers(dest="incident_cmd", required=True)
    incident_sub.add_parser("list")

    import_p = sub.add_parser("import")
    import_p.add_argument("file")
    import_p.add_argument("--format", choices=["json", "csv"], default="json")
    export_p = sub.add_parser("export")
    export_p.add_argument("--format", choices=["json"], default="json")

    args = parser.parse_args(argv)
    args.json_output = bool(args.json_output or json_output)
    if args.resource == "server":
        return _server(args)

    client = ApiClient(args.server_url, args.api_token)
    try:
        result = _dispatch_client(args, client)
    except RuntimeError as exc:
        print(f"pulsewatch: {exc}", file=sys.stderr)
        return 1
    _print(result, args.json_output)
    return 0


def _server(args) -> int:
    cfg = load_config()
    if args.host:
        cfg = dataclasses.replace(cfg, host=args.host)
    if args.port:
        cfg = dataclasses.replace(cfg, port=args.port)
    if args.db_path:
        cfg = dataclasses.replace(cfg, db_path=args.db_path)
    store = SQLiteStore(cfg.db_path)
    service = PulsewatchService(store, cfg)
    print(f"Pulsewatch serving on http://{cfg.host}:{cfg.port}", flush=True)
    serve(service, cfg)
    return 0


def _dispatch_client(args, client: ApiClient):
    if args.resource == "monitors":
        if args.monitor_cmd == "list":
            return client.request("GET", "/api/v1/monitors")
        if args.monitor_cmd == "get":
            return client.request("GET", f"/api/v1/monitors/{args.id}")
        if args.monitor_cmd == "create":
            return client.request("POST", "/api/v1/monitors", _read_json(args.file))
        if args.monitor_cmd == "create-from-curl":
            curl_parts = list(args.curl)
            if curl_parts and curl_parts[0] == "--":
                curl_parts = curl_parts[1:]
            curl = " ".join(curl_parts).strip()
            body = {"name": args.name, "owners": [{"email": owner} for owner in args.owner], "request": _curl_to_request(curl)}
            return client.request("POST", "/api/v1/monitors", body)
        if args.monitor_cmd == "update":
            return client.request("PATCH", f"/api/v1/monitors/{args.id}", _read_json(args.file))
        if args.monitor_cmd == "delete":
            return client.request("DELETE", f"/api/v1/monitors/{args.id}")
        if args.monitor_cmd == "enable":
            return client.request("POST", f"/api/v1/monitors/{args.id}/enable")
        if args.monitor_cmd == "disable":
            return client.request("POST", f"/api/v1/monitors/{args.id}/disable")
        if args.monitor_cmd == "run":
            return client.request("POST", f"/api/v1/monitors/{args.id}/run")
        if args.monitor_cmd == "results":
            return client.request("GET", f"/api/v1/monitors/{args.id}/results?limit={args.limit}")
    if args.resource == "incidents" and args.incident_cmd == "list":
        return client.request("GET", "/api/v1/incidents")
    if args.resource == "import":
        if args.format == "csv":
            with open(args.file, encoding="utf-8") as fh:
                return client.request("POST", "/api/v1/import", {"csv": fh.read()})
        return client.request("POST", "/api/v1/import", _read_json(args.file))
    if args.resource == "export":
        return client.request("GET", "/api/v1/export")
    raise RuntimeError("unsupported command")


def _curl_to_request(command: str) -> dict:
    from .curl_parser import parse_curl

    return parse_curl(command)


def _read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _print(payload, json_output: bool) -> None:
    if json_output or not isinstance(payload, dict) or "items" not in payload:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    items = payload["items"]
    if not items:
        print("No items")
        return
    if "current_status" in items[0]:
        print(f"{'NAME':20} {'STATUS':8} {'FAILS':5} {'LAST CHECK':24} {'OWNER'}")
        for item in items:
            owners = item.get("owners") or []
            owner = owners[0]["email"] + (f",+{len(owners)-1}" if len(owners) > 1 else "") if owners else "-"
            print(f"{item['name'][:20]:20} {item.get('current_status','unknown')[:8]:8} {str(item.get('consecutive_failures',0)):5} {str(item.get('last_checked_at') or '-')[:24]:24} {owner}")
        return
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
