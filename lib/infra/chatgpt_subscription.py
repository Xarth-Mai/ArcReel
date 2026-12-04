"""Sign in with ChatGPT for an owner-controlled ArcReel deployment."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import os
import secrets
import stat
import time
import uuid
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import urlencode

import httpx
import jwt
import portalocker
from pydantic import BaseModel, Field, ValidationError

from lib.infra.app_data_dir import app_data_dir
from lib.infra.async_thread import run_sync_transaction
from lib.infra.json_io import atomic_write_bytes

API_BASE_URL = "https://api.openai.com/v1"
_ISSUER = "https://auth.openai.com"
_DISCOVERY = f"{_ISSUER}/.well-known/openid-configuration"
_TOKEN = f"{_ISSUER}/api/accounts/oauth/token"
_DYNAMIC_CLIENT = "dynamic_agent_client"
_PLAN_SCOPES = frozenset({"offline_access", "resource.invoke", "chatgpt.tokens.use.direct"})
_REQUEST_SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
_INVALID_REFRESH = frozenset(
    {
        "invalid_grant",
        "invalid_refresh_token",
        "token_expired",
        "refresh_token_expired",
        "refresh_token_invalidated",
        "refresh_token_reused",
    }
)


class SubscriptionError(RuntimeError):
    """An error safe to show without including provider responses or credentials."""


class _RemoteError(SubscriptionError):
    def __init__(self, action: str, status: int, code: str | None = None):
        self.status = status
        self.code = code
        super().__init__(f"ChatGPT {action} returned HTTP {status}.")


class SubscriptionModel(TypedDict):
    slug: str
    display_name: str


class SubscriptionStatus(TypedDict):
    configured: bool
    connected: bool
    email: str | None


class _Tokens(BaseModel):
    access_token: str = Field(min_length=1, repr=False)
    refresh_token: str = Field(min_length=1, repr=False)
    id_token: str = Field(min_length=1, repr=False)
    scopes: tuple[str, ...]
    expires_at: float = Field(allow_inf_nan=False)
    earliest_refresh_at: float = Field(default=0, allow_inf_nan=False)


class _Registration(BaseModel):
    client_id: str = Field(pattern=r"^oaiapp_[a-zA-Z0-9_-]+$")
    subject: str = Field(min_length=1, repr=False)
    email: str | None = None
    tokens: _Tokens | None = Field(default=None, repr=False)


@dataclass(frozen=True)
class AuthorizationAttempt:
    url: str = field(repr=False)
    redirect_uri: str
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    verifier: str = field(repr=False)
    client_id: str
    subject: str | None = field(repr=False)


def _validate_private(path: Path, *, directory: bool = False) -> None:
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077)):
        raise SubscriptionError("ChatGPT credentials must be stored in owner-only files and directories.")


def _load_private(path: Path) -> Any:
    _validate_private(path)
    return json.loads(path.read_bytes())


def _save_private(path: Path, payload: Any) -> None:
    atomic_write_bytes(path, json.dumps(payload).encode(), journal=False)
    if os.name == "posix":
        descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _proxy_options(proxy: str | None) -> dict[str, Any]:
    if not proxy:
        raise SubscriptionError("Configure ARCREEL_CHATGPT_SOCKS_PROXY to use ChatGPT subscription.")
    try:
        address = httpx.URL(proxy)
        if (
            address.scheme not in ("socks5", "socks5h")
            or not address.host
            or not address.port
            or address.path not in ("", "/")
            or address.query
            or address.fragment
        ):
            raise ValueError
        return {"proxy": address.copy_with(scheme="socks5h"), "trust_env": False, "follow_redirects": False}
    except (ValueError, httpx.InvalidURL):
        raise SubscriptionError("ChatGPT requires a SOCKS5 proxy URL with a host and port.") from None


def _openai_endpoint(value: object) -> str:
    if isinstance(value, str):
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL:
            raise SubscriptionError("ChatGPT returned an invalid authorization endpoint.") from None
        if (
            url.scheme == "https"
            and url.host == "auth.openai.com"
            and url.port in (None, 443)
            and url.path.startswith("/")
            and not (url.username or url.password or url.query or url.fragment)
        ):
            return value
    raise SubscriptionError("ChatGPT returned an invalid authorization endpoint.")


def _request(
    client: httpx.Client,
    action: str,
    method: str,
    url: str,
    *,
    data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    try:
        response = client.request(method, url, data=data, headers=headers)
    except httpx.HTTPError:
        raise SubscriptionError(f"ChatGPT {action} could not connect through the configured SOCKS5 proxy.") from None
    if response.status_code != 200:
        try:
            code = response.json().get("error")
        except (ValueError, AttributeError):
            code = None
        known_code = code if isinstance(code, str) and code in _INVALID_REFRESH else None
        raise _RemoteError(action, response.status_code, known_code)
    return response


def _json_object(response: httpx.Response, action: str) -> dict[str, Any]:
    try:
        result = response.json()
        if isinstance(result, dict):
            return result
    except ValueError:
        pass
    raise SubscriptionError(f"ChatGPT returned an invalid {action} response.")


def _discovery(client: httpx.Client) -> dict[str, Any]:
    settings = _json_object(_request(client, "OAuth discovery", "GET", _DISCOVERY), "OAuth discovery")
    if settings.get("issuer") != _ISSUER:
        raise SubscriptionError("ChatGPT returned an unexpected OAuth issuer.")
    return settings


def _verify_identity(client: httpx.Client, token: str, client_id: str, nonce: str | None = None) -> dict[str, Any]:
    try:
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(key_id, str) or not key_id:
            raise ValueError
        jwks_uri = _openai_endpoint(_discovery(client).get("jwks_uri"))
        jwks = _json_object(_request(client, "signing keys", "GET", jwks_uri), "signing keys")
        keys = jwt.PyJWKSet.from_dict(jwks).keys
        signing_key = next(key.key for key in keys if key.key_id == key_id and key.public_key_use in (None, "sig"))
        identity = jwt.decode(
            token,
            key=signing_key,
            algorithms=["RS256"],
            issuer=_ISSUER,
            audience=client_id,
            options={"require": ["iss", "aud", "sub", "exp", "iat", "nonce"]},
            leeway=5,
        )
        token_nonce = identity.get("nonce")
        audience = identity["aud"]
        check_authorized_party = "azp" in identity or (isinstance(audience, list) and len(audience) > 1)
        if (
            not isinstance(token_nonce, str)
            or (nonce is not None and not secrets.compare_digest(token_nonce.encode(), nonce.encode()))
            or not isinstance(identity["sub"], str)
            or not identity["sub"].strip()
            or (check_authorized_party and identity.get("azp") != client_id)
        ):
            raise ValueError
    except (jwt.PyJWTError, StopIteration, TypeError, ValueError):
        raise SubscriptionError("ChatGPT returned an invalid identity token.") from None
    return identity


def _token_set(data: dict[str, Any], previous: _Tokens | None = None) -> _Tokens:
    try:
        scope = data.get("scope")
        fallback_scopes = previous.scopes if previous else ()
        scopes = tuple(scope.split()) if scope is not None else fallback_scopes
        if not _PLAN_SCOPES.issubset(scopes):
            raise SubscriptionError("The ChatGPT account did not grant subscription usage and offline access.")
        expires_in = float(data["expires_in"])
        if not math.isfinite(expires_in) or expires_in <= 0 or data["token_type"].casefold() != "bearer":
            raise ValueError
        earliest = data.get("earliest_refresh_at")
        if isinstance(earliest, str):
            try:
                earliest = float(earliest)
            except ValueError:
                timestamp = datetime.fromisoformat(earliest)
                if timestamp.tzinfo is None:
                    raise ValueError from None
                earliest = timestamp.timestamp()
        return _Tokens(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            id_token=previous.id_token if previous else data["id_token"],
            scopes=scopes,
            expires_at=time.time() + expires_in,
            earliest_refresh_at=float(earliest) if earliest is not None else 0,
        )
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        raise SubscriptionError("ChatGPT returned invalid session credentials.") from None


class SubscriptionSession:
    """Keep one account registration in the private state directory for this runtime."""

    def __init__(self, state_dir: Path, proxy: str | None):
        self._state_dir = state_dir
        self._profile = state_dir / "session.json"
        self._host = state_dir / "host.json"
        self._proxy = proxy

    @classmethod
    def from_environment(cls) -> SubscriptionSession:
        state = os.environ.get("ARCREEL_CHATGPT_STATE_DIR")
        return cls(
            Path(state).expanduser() if state else app_data_dir() / "runtime" / "chatgpt-subscription",
            os.environ.get("ARCREEL_CHATGPT_SOCKS_PROXY"),
        )

    def http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(None, connect=15, write=15, pool=15), **_proxy_options(self._proxy)
        )

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=15, **_proxy_options(self._proxy))

    @contextmanager
    def _locked(self) -> Generator[None]:
        try:
            self._state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            _validate_private(self._state_dir, directory=True)
            with portalocker.Lock(self._state_dir / ".session.lock", mode="a", timeout=45):
                yield
        except (OSError, portalocker.LockException, ValidationError, ValueError):
            raise SubscriptionError("Could not read or update the private ChatGPT session.") from None

    def _registration(self) -> _Registration | None:
        try:
            return _Registration.model_validate(_load_private(self._profile))
        except FileNotFoundError:
            return None

    def _save(self, record: _Registration) -> None:
        _save_private(self._profile, record.model_dump(mode="json"))

    def _host_id(self) -> str:
        try:
            return uuid.UUID(str(_load_private(self._host))).urn
        except FileNotFoundError:
            host_id = uuid.uuid4().urn
            _save_private(self._host, host_id)
            return host_id

    def _status(self) -> SubscriptionStatus:
        with self._locked():
            record = self._registration()
            return {
                "configured": bool(self._proxy),
                "connected": bool(record and record.tokens and _PLAN_SCOPES.issubset(record.tokens.scopes)),
                "email": record.email if record else None,
            }

    async def status(self) -> SubscriptionStatus:
        return await run_sync_transaction(self._status)

    def _access_token(self) -> str:
        _proxy_options(self._proxy)
        with self._locked():
            record = self._registration()
            if record is None or record.tokens is None or not _PLAN_SCOPES.issubset(record.tokens.scopes):
                raise SubscriptionError("Sign in with ChatGPT to enable subscription usage.")
            tokens = record.tokens
            now = time.time()
            if now < tokens.expires_at - 60 or now < min(tokens.earliest_refresh_at, tokens.expires_at):
                return tokens.access_token
            if now < tokens.earliest_refresh_at:
                raise SubscriptionError("The ChatGPT token expired before its allowed refresh time.")
            try:
                with self._client() as client:
                    data = _json_object(
                        _request(
                            client,
                            "token refresh",
                            "POST",
                            _TOKEN,
                            data={
                                "grant_type": "refresh_token",
                                "client_id": record.client_id,
                                "resource": API_BASE_URL,
                                "refresh_token": tokens.refresh_token,
                            },
                        ),
                        "token refresh",
                    )
                renewed = _token_set(data, tokens)
            except _RemoteError as exc:
                if exc.code in _INVALID_REFRESH:
                    self._save(record.model_copy(update={"tokens": None}))
                    raise SubscriptionError("The ChatGPT session expired or was revoked. Sign in again.") from None
                raise
            self._save(record.model_copy(update={"tokens": renewed}))
            return renewed.access_token

    async def access_token(self) -> str:
        return await run_sync_transaction(self._access_token)

    def _list_models(self, token: str) -> tuple[SubscriptionModel, ...]:
        with self._client() as client:
            response = _request(
                client,
                "model catalog",
                "GET",
                f"{API_BASE_URL}/models",
                headers={
                    "Authorization": f"Bearer {token}",
                },
            )
        models = _json_object(response, "model catalog").get("models")
        if not isinstance(models, list):
            raise SubscriptionError("ChatGPT returned an invalid subscription model catalog.")
        result: list[SubscriptionModel] = []
        for model in models:
            if isinstance(model, dict) and model.get("visibility") == "list":
                slug, name = model.get("slug"), model.get("display_name")
                if isinstance(slug, str) and slug and isinstance(name, str) and name:
                    result.append({"slug": slug, "display_name": name})
        return tuple(result)

    async def list_models(self) -> tuple[SubscriptionModel, ...]:
        return await asyncio.to_thread(self._list_models, await self.access_token())

    def _logout(self) -> bool:
        with self._locked():
            record = self._registration()
            if record is None or record.tokens is None:
                return True
            try:
                for attempt in range(2):
                    try:
                        with self._client() as client:
                            endpoint = _openai_endpoint(_discovery(client).get("revocation_endpoint"))
                            response = _request(
                                client,
                                "token revocation",
                                "POST",
                                endpoint,
                                data={
                                    "client_id": record.client_id,
                                    "token_type_hint": "refresh_token",
                                    "token": record.tokens.refresh_token,
                                },
                            )
                        return not response.content
                    except SubscriptionError as exc:
                        if attempt or (isinstance(exc, _RemoteError) and exc.status < 500):
                            return False
                        time.sleep(1)
                return False
            finally:
                self._save(record.model_copy(update={"tokens": None}))

    async def logout(self) -> bool:
        return await run_sync_transaction(self._logout)

    def begin_authorization(self, port: int) -> AuthorizationAttempt:
        _proxy_options(self._proxy)
        if not 1 <= port <= 65535:
            raise SubscriptionError("Choose a valid loopback OAuth callback port.")
        with self._locked():
            registration = self._registration()
            host_id = self._host_id()
        redirect_uri = f"http://127.0.0.1:{port}/auth/callback"
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        client_id = registration.client_id if registration else _DYNAMIC_CLIENT
        params = {
            "client_id": client_id,
            "ext_agent_host_id": host_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": _REQUEST_SCOPES,
            "resource": API_BASE_URL,
            "state": state,
            "nonce": nonce,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        if not registration:
            params["agent_name_hint"] = "ArcReel"
        url = f"{_ISSUER}/api/accounts/authorize?{urlencode(params)}"
        return AuthorizationAttempt(
            url, redirect_uri, state, nonce, verifier, client_id, registration.subject if registration else None
        )

    def complete_authorization(
        self, attempt: AuthorizationAttempt, callback: Mapping[str, str], *, transfer_file: Path | None = None
    ) -> SubscriptionStatus:
        if not secrets.compare_digest(callback.get("state", "").encode(), attempt.state.encode()):
            raise SubscriptionError("The ChatGPT authorization response did not match this sign-in attempt.")
        code = callback.get("code")
        if "error" in callback or not code:
            raise SubscriptionError("ChatGPT authorization was declined or interrupted.")
        client_id = callback.get("client_id", attempt.client_id)
        if attempt.client_id != _DYNAMIC_CLIENT and client_id != attempt.client_id:
            raise SubscriptionError("ChatGPT returned a different client registration.")
        try:
            record = _Registration(client_id=client_id, subject="pending")
        except ValidationError:
            raise SubscriptionError("ChatGPT did not return a valid issued client ID.") from None
        with self._client() as client:
            data = _json_object(
                _request(
                    client,
                    "token exchange",
                    "POST",
                    _TOKEN,
                    data={
                        "grant_type": "authorization_code",
                        "client_id": client_id,
                        "resource": API_BASE_URL,
                        "code": code,
                        "redirect_uri": attempt.redirect_uri,
                        "code_verifier": attempt.verifier,
                    },
                ),
                "token exchange",
            )
            tokens = _token_set(data)
            identity = _verify_identity(client, tokens.id_token, client_id, attempt.nonce)
        if attempt.subject is not None and attempt.subject != identity["sub"]:
            raise SubscriptionError("ChatGPT returned a different account for this registration.")
        email = identity.get("email")
        record = record.model_copy(
            update={"subject": identity["sub"], "email": email if isinstance(email, str) else None, "tokens": tokens}
        )
        with self._locked():
            self._check_replacement(record)
            if transfer_file is None:
                self._save(record)
            else:
                if transfer_file.exists() or transfer_file.is_symlink():
                    raise SubscriptionError("Choose a new file for the protected ChatGPT credential transfer.")
                _save_private(transfer_file, record.model_dump(mode="json"))
                if self._registration() is None:
                    self._save(record.model_copy(update={"tokens": None}))
        return {"configured": True, "connected": transfer_file is None, "email": record.email}

    def _check_replacement(self, record: _Registration) -> None:
        existing = self._registration()
        if existing and (existing.client_id, existing.subject) != (record.client_id, record.subject):
            raise SubscriptionError("The selected ChatGPT account has a different registration from this runtime.")

    def import_transfer(self, transfer_file: Path) -> None:
        with self._locked():
            self._host_id()
            record = _Registration.model_validate(_load_private(transfer_file))
            tokens = record.tokens
            if tokens is None or not _PLAN_SCOPES.issubset(tokens.scopes) or tokens.expires_at <= time.time():
                raise SubscriptionError("Transfer a freshly authorized ChatGPT subscription session.")
            self._check_replacement(record)
            with self._client() as client:
                identity = _verify_identity(client, tokens.id_token, record.client_id)
            if identity["sub"] != record.subject:
                raise SubscriptionError("The transferred ChatGPT account does not match its identity token.")
            email = identity.get("email")
            self._save(record.model_copy(update={"email": email if isinstance(email, str) else None}))
