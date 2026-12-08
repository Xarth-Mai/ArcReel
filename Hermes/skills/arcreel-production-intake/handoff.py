"""Send the first production message to ArcReel's existing Assistant API."""

import json
import os
import sys
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import quote, urlsplit


def main() -> None:
    project, brief = sys.argv[1:]
    endpoint = os.environ["ARCREEL_MCP_URL"].rstrip("/")
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or not url.path.endswith("/mcp") or url.query or url.fragment:
        raise SystemExit("Expected an HTTPS ArcReel /mcp URL")
    content = Path(brief).read_text(encoding="utf-8").strip()
    if not content:
        raise SystemExit("Production brief is empty")
    body = {"content": content, "client_key": f"hermes-production-v1:{project}"}
    api = f"{url.path.removesuffix('/mcp')}/api/v1/projects/{quote(project, safe='')}/assistant/sessions/send"
    connection = HTTPSConnection(url.hostname, url.port, timeout=75)
    try:
        connection.request(
            "POST",
            api,
            body=json.dumps(body),
            headers={"Authorization": f"Bearer {os.environ['ARCREEL_API_KEY']}", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise SystemExit(f"ArcReel returned HTTP {response.status}; inspect the native session before retrying")
        result = json.load(response)
    except (HTTPException, OSError, ValueError) as exc:
        raise SystemExit(
            f"ArcReel acceptance unverified ({type(exc).__name__}); inspect the native session before retrying"
        ) from None
    finally:
        connection.close()
    if result.get("status") != "accepted" or not result.get("session_id"):
        raise SystemExit("ArcReel acceptance unverified; inspect the native session before retrying")
    print(json.dumps({"status": result["status"], "session_id": result["session_id"]}))


if __name__ == "__main__":
    main()
