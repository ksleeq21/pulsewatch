from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .config import AppConfig
from .service import PulsewatchService


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def make_handler(service: PulsewatchService, config: AppConfig):
    class Handler(BaseHTTPRequestHandler):
        server_version = "PulsewatchHTTP/0.1"

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_PATCH(self) -> None:
            self._handle("PATCH")

        def do_DELETE(self) -> None:
            self._handle("DELETE")

        def log_message(self, format: str, *args) -> None:
            return

        def _handle(self, method: str) -> None:
            try:
                if not self._authorized():
                    raise ApiError(401, "unauthorized")
                payload = self._route(method)
                self._json(200, payload)
            except ApiError as exc:
                self._json(exc.status, {"error": exc.message})
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:
                self._json(500, {"error": exc.__class__.__name__, "message": str(exc)})

        def _authorized(self) -> bool:
            if self.path == "/health":
                return True
            if not config.api_token:
                return True
            auth = self.headers.get("Authorization", "")
            token = self.headers.get("X-API-Token", "")
            return auth == f"Bearer {config.api_token}" or token == config.api_token

        def _route(self, method: str):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            parts = [part for part in path.split("/") if part]
            query = parse_qs(parsed.query)

            if method == "GET" and path == "/health":
                return {"status": "ok", "service": "pulsewatch"}
            if method == "GET" and path == "/api/v1/config":
                return service.config_payload()
            if method == "PATCH" and path == "/api/v1/config":
                return service.update_config(self._body())
            if method == "GET" and path == "/api/v1/stats":
                return service.stats()
            if method == "GET" and path == "/api/v1/export":
                return service.export_data()
            if method == "POST" and path == "/api/v1/import":
                body = self._body()
                if isinstance(body, dict) and "csv" in body:
                    return service.import_csv(body["csv"])
                return service.import_json(body)
            if parts == ["api", "v1", "monitors"]:
                if method == "GET":
                    return {"items": service.list_monitors()}
                if method == "POST":
                    return service.create_monitor(self._body())
            if len(parts) == 4 and parts[:3] == ["api", "v1", "monitors"]:
                monitor_id = parts[3]
                if method == "GET":
                    monitor = service.get_monitor(monitor_id)
                    if not monitor:
                        raise ApiError(404, "monitor not found")
                    return monitor
                if method == "PATCH":
                    monitor = service.update_monitor(monitor_id, self._body())
                    if not monitor:
                        raise ApiError(404, "monitor not found")
                    return monitor
                if method == "DELETE":
                    if not service.delete_monitor(monitor_id):
                        raise ApiError(404, "monitor not found")
                    return {"deleted": True}
            if len(parts) == 5 and parts[:3] == ["api", "v1", "monitors"]:
                monitor_id, action = parts[3], parts[4]
                if method == "POST" and action == "enable":
                    return service.set_enabled(monitor_id, True) or _missing()
                if method == "POST" and action == "disable":
                    return service.set_enabled(monitor_id, False) or _missing()
                if method == "POST" and action == "run":
                    return service.run_monitor(monitor_id) or _missing()
                if method == "GET" and action == "results":
                    limit = int(query.get("limit", ["10"])[0])
                    return {"monitor_id": monitor_id, "results": service.list_results(monitor_id, limit)}
            if parts == ["api", "v1", "incidents"] and method == "GET":
                return {"items": service.list_incidents()}
            if len(parts) == 4 and parts[:3] == ["api", "v1", "incidents"] and method == "GET":
                incident = service.get_incident(parts[3])
                if not incident:
                    raise ApiError(404, "incident not found")
                return incident
            raise ApiError(404, "not found")

        def _body(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length == 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw)

        def _json(self, status: int, payload) -> None:
            raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    return Handler


def _missing():
    raise ApiError(404, "monitor not found")


def serve(service: PulsewatchService, config: AppConfig) -> None:
    service.start_scheduler()
    server = ThreadingHTTPServer((config.host, config.port), make_handler(service, config))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return
    finally:
        service.stop_scheduler()
        server.server_close()
