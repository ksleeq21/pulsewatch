from __future__ import annotations

import shlex


def parse_curl(command: str) -> dict:
    tokens = shlex.split(command)
    if not tokens or tokens[0] != "curl":
        raise ValueError("curl command must start with 'curl'")

    request: dict = {"method": "GET", "headers": {}}
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token in ("-X", "--request"):
            index += 1
            request["method"] = tokens[index].upper()
        elif token in ("-H", "--header"):
            index += 1
            header = tokens[index]
            name, sep, value = header.partition(":")
            if not sep:
                raise ValueError(f"invalid header: {header}")
            request.setdefault("headers", {})[name.strip()] = value.strip()
        elif token in ("-d", "--data", "--data-raw", "--data-binary"):
            index += 1
            request["body"] = tokens[index]
            if request.get("method") == "GET":
                request["method"] = "POST"
        elif token in ("--max-time", "--connect-timeout"):
            index += 1
            request["timeout_seconds"] = int(float(tokens[index]))
        elif token.startswith("http://") or token.startswith("https://"):
            request["url"] = token
        elif token.startswith("-"):
            raise ValueError(f"unsupported curl option: {token}")
        else:
            if "url" not in request:
                request["url"] = token
        index += 1

    if "url" not in request:
        raise ValueError("curl command must include a URL")
    if not request["headers"]:
        request.pop("headers")
    return request
