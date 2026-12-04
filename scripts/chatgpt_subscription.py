"""Authorize ChatGPT in a local browser and provision an ArcReel runtime."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlsplit

from lib.infra.chatgpt_subscription import AuthorizationAttempt, SubscriptionError, SubscriptionSession


class CallbackServer(HTTPServer):
    attempt: AuthorizationAttempt
    callback: dict[str, str] | None = None


class CallbackHandler(BaseHTTPRequestHandler):
    def setup(self) -> None:
        self.request.settimeout(3)
        super().setup()

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        try:
            url = urlsplit(self.path)
            fields = parse_qs(url.query, keep_blank_values=True, max_num_fields=20)
        except ValueError:
            self.send_error(400)
            return
        server = cast(CallbackServer, self.server)
        host = f"127.0.0.1:{server.server_port}"
        if url.path != "/auth/callback" or self.headers.get("Host") != host:
            self.send_error(404)
            return
        state = fields.get("state", [])
        if (
            len(state) != 1
            or not secrets.compare_digest(state[0].encode(), server.attempt.state.encode())
            or any(len(values) != 1 for values in fields.values())
        ):
            self.send_error(400)
            return
        server.callback = {name: values[0] for name, values in fields.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(b"Authorization response received. Return to the ArcReel terminal for the result.")


def _login(session: SubscriptionSession, transfer: Path | None) -> None:
    if transfer and (transfer.exists() or transfer.is_symlink()):
        raise SubscriptionError("Choose a new file for the protected ChatGPT credential transfer.")
    with CallbackServer(("127.0.0.1", 0), CallbackHandler) as server:
        server.timeout = 1
        server.attempt = session.begin_authorization(server.server_port)
        try:
            opened = webbrowser.open(server.attempt.url)
        except webbrowser.Error:
            opened = False
        if not opened:
            print(f"Open this sign-in URL in the browser on this device:\n{server.attempt.url}", flush=True)
        deadline = time.monotonic() + 300
        while server.callback is None and time.monotonic() < deadline:
            server.handle_request()
        if server.callback is None:
            raise SubscriptionError("ChatGPT authorization timed out.")
        session.complete_authorization(server.attempt, server.callback, transfer_file=transfer)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    login = commands.add_parser("login")
    login.add_argument("--transfer", type=Path, help="Write protected credentials for transfer to the target runtime.")
    importing = commands.add_parser("import")
    importing.add_argument("credential_file", type=Path)
    for command in (login, importing):
        command.add_argument(
            "--allow-background",
            action="store_true",
            required=True,
            help="Authorize this owner-controlled ArcReel runtime to use the subscription for queued tasks.",
        )
    commands.add_parser("status")
    commands.add_parser("logout")
    args = parser.parse_args()
    session = SubscriptionSession.from_environment()
    try:
        if args.command == "login":
            _login(session, args.transfer)
            if args.transfer:
                print("Protected credentials written. Transfer the file securely and import it on the target runtime.")
            else:
                print("ChatGPT subscription connected.")
        elif args.command == "import":
            session.import_transfer(args.credential_file)
            print("ChatGPT subscription connected on this runtime.")
        elif args.command == "status":
            print(json.dumps(asyncio.run(session.status()), ensure_ascii=False))
        elif asyncio.run(session.logout()):
            print("Signed out of ChatGPT subscription.")
        else:
            print("Signed out locally. OpenAI did not confirm the revocation. Check ChatGPT Settings.", file=sys.stderr)
            return 1
    except (OSError, SubscriptionError) as exc:
        message = (
            str(exc) if isinstance(exc, SubscriptionError) else "Could not start the local authorization listener."
        )
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
