from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class ApiClient:
    def __init__(self, server_url: str, api_token: str | None = None):
        self.server_url = server_url.rstrip("/")
        self.api_token = api_token

    def request(self, method: str, path: str, body: Any = None) -> Any:
        data = None
        headers = {"Content-Type": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.server_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
            except Exception:
                payload = {"error": exc.reason}
            raise RuntimeError(f"{exc.code}: {payload}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"failed to connect to Pulsewatch server at {self.server_url}: {exc.reason}") from exc
