from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
import respx

from lib.infra.chatgpt_subscription import API_BASE_URL, SubscriptionError, SubscriptionSession

ISSUER = "https://auth.openai.com"
TOKEN_URL = f"{ISSUER}/api/accounts/oauth/token"
DISCOVERY_URL = f"{ISSUER}/.well-known/openid-configuration"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
REVOKE_URL = f"{ISSUER}/api/accounts/oauth/revoke"
PROXY_URL = "socks5h://username:private-password@127.0.0.1:1080"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"


@pytest.fixture
def openai(respx_mock: respx.MockRouter):
    key = {
        "kty": "RSA",
        "kid": "test-signing-key",
        "use": "sig",
        "e": "AQAB",
        "n": (
            "zVUhE2yBLiNnhV52IjH_d4BuUds0L98I2mXIRX7aPA24UqAHdu9PEspFLFKHo07-"
            "9JHjRfKKzId07diWWFmvNArspVaEBBJgdpYQtN6lUNIDo-KNDl98nmgCJUX8Iyy5r-IHaWXrStYy_T1AEAFos8W_-"
            "twBMvR6geKuycSErh1-1z_cuDxRl76-sbfrP1asJ47yFYqV27Kj8i5CQUnn4zVCcMVvOoGFG1OZGd6MH6ZdZWE"
            "--bV17gB1LmPrwoIwUtJA3r40Xxs5PXXGlhDnuuSJjaHoGZDbAwcFciTDA1n1mSvPq35d1obKU8icAwrTHTruA"
            "OiM_FgWq-D8y36THQ"
        ),
    }
    private_exponent = (
        "JZec1yAJ5IcR2F6LdUY_FcNbLzxZKRyF0-pHiMWpMc53PRVUWIeGrBOBJ5SyhYkcb21YNUGq_LgeBb-eAu3kgD"
        "wxyDF3OQGeTIe75klO7eWNSg9bsNJ1j9DN98IA3_W7x0I0Bi1lLw3ZRvjURjnjz-"
        "n39Hcb9xbAaRA13PXQLsoecUIW30G28WJktogrtSm7QyZpiDUldB8eUqL45sDU5hoRmaJJ2YUUfn6eYEB4YFZV"
        "tV8RhZBGDABm-BBK21omANH2T9XryQYJ5hdy-gyX-gDzLk9wXjy2h9K8zp-"
        "QJA1kvZgQdFfkMhUQTSyDkSj6fq6k1GFv56eXpe0qjw3Exw"
    )
    respx_mock.get(DISCOVERY_URL).respond(
        json={"issuer": ISSUER, "jwks_uri": JWKS_URL, "revocation_endpoint": REVOKE_URL}
    )
    respx_mock.get(JWKS_URL).respond(json={"keys": [key]})
    return jwt.algorithms.RSAAlgorithm.from_jwk({**key, "d": private_exponent})


def test_oauth_transfer_uses_pkce_and_keeps_vm_host_identity(tmp_path: Path, openai, respx_mock: respx.MockRouter):
    local = SubscriptionSession(tmp_path / "local", PROXY_URL)
    remote = SubscriptionSession(tmp_path / "remote", PROXY_URL)
    auth = local.begin_authorization(8123)
    remote_id = parse_qs(urlsplit(remote.begin_authorization(8123).url).query)["ext_agent_host_id"]
    query = parse_qs(urlsplit(auth.url).query)
    assert query["client_id"] == ["dynamic_agent_client"]
    assert query["ext_agent_host_id"] != remote_id
    assert query["redirect_uri"] == ["http://127.0.0.1:8123/auth/callback"]
    callback = {"code": "mock-code", "state": query["state"][0], "client_id": "oaiapp_123"}
    id_token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": callback["client_id"],
            "sub": "mock-account",
            "email": "owner@example.net",
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
            "nonce": query["nonce"][0],
        },
        openai,
        algorithm="RS256",
        headers={"kid": "test-signing-key"},
    )
    exchange = respx_mock.post(TOKEN_URL).respond(
        json={
            "access_token": "initial-access-token",
            "refresh_token": "initial-refresh-token",
            "id_token": id_token,
            "scope": SCOPES,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    with pytest.raises(SubscriptionError, match="did not match"):
        local.complete_authorization(auth, {**callback, "state": "different"})
    assert not exchange.called
    transfer = tmp_path / "transfer.json"
    local.complete_authorization(auth, callback, transfer_file=transfer)
    assert transfer.stat().st_mode & 0o777 == 0o600
    grant = parse_qs(exchange.calls.last.request.content.decode())
    assert grant["client_id"] == ["oaiapp_123"]
    assert grant["redirect_uri"] == query["redirect_uri"]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(grant["code_verifier"][0].encode()).digest()).rstrip(b"=")
    assert query["code_challenge"] == [challenge.decode()]
    assert not asyncio.run(local.status())["connected"]
    local_returning = parse_qs(urlsplit(local.begin_authorization(8124).url).query)
    assert local_returning["client_id"] == ["oaiapp_123"]

    remote.import_transfer(transfer)
    assert asyncio.run(remote.access_token()) == "initial-access-token"
    assert asyncio.run(remote.status()) == {"configured": True, "connected": True, "email": "owner@example.net"}
    returning = parse_qs(urlsplit(remote.begin_authorization(8124).url).query)
    assert returning["client_id"] == ["oaiapp_123"]
    assert returning["ext_agent_host_id"] == remote_id


@pytest.mark.asyncio
async def test_concurrent_refresh_rotates_once_and_logout_keeps_registration(
    tmp_path: Path, respx_mock: respx.MockRouter
):
    state = tmp_path / "private"
    state.mkdir(mode=0o700)
    profile = state / "session.json"
    profile.write_text("""{"client_id":"oaiapp_123", "subject":"owner", "email":"owner@example.net", "tokens":{
        "access_token":"expired-access", "refresh_token":"previous-refresh", "id_token":"identity-token",
        "scopes":["offline_access","resource.invoke","chatgpt.tokens.use.direct"], "expires_at":1}}""")
    profile.chmod(0o600)
    session = SubscriptionSession(state, PROXY_URL)
    independent = SubscriptionSession(state, PROXY_URL)
    refresh = respx_mock.post(TOKEN_URL).respond(
        json={
            "access_token": "renewed-access",
            "refresh_token": "replacement-refresh",
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    )
    assert await asyncio.gather(session.access_token(), independent.access_token()) == ["renewed-access"] * 2
    assert refresh.call_count == 1
    grant = parse_qs(refresh.calls.last.request.content.decode())
    assert grant == {
        "client_id": ["oaiapp_123"],
        "grant_type": ["refresh_token"],
        "resource": [API_BASE_URL],
        "refresh_token": ["previous-refresh"],
    }
    model_catalog = respx_mock.get(f"{API_BASE_URL}/models").respond(
        json={
            "models": [
                {"slug": "available-model", "display_name": "Available Model", "visibility": "list"},
                {"slug": "hidden-model", "display_name": "Hidden Model", "visibility": "hidden"},
            ]
        }
    )
    assert await independent.list_models() == ({"slug": "available-model", "display_name": "Available Model"},)
    assert model_catalog.calls.last.request.headers["Authorization"] == "Bearer renewed-access"

    respx_mock.get(DISCOVERY_URL).respond(json={"issuer": ISSUER, "revocation_endpoint": REVOKE_URL})
    revocation = respx_mock.post(REVOKE_URL).respond(200)
    assert await session.logout()
    assert parse_qs(revocation.calls.last.request.content.decode())["token"] == ["replacement-refresh"]
    assert not (await independent.status())["connected"]
    assert "identity-token" not in await asyncio.to_thread(profile.read_text)
    with pytest.raises(SubscriptionError, match="Sign in with ChatGPT"):
        await independent.access_token()


def test_missing_proxy_fails_closed_without_leaking_proxy_credentials(tmp_path: Path):
    with pytest.raises(SubscriptionError, match="ARCREEL_CHATGPT_SOCKS_PROXY"):
        SubscriptionSession(tmp_path, None).http_client()
    with pytest.raises(SubscriptionError) as error:
        SubscriptionSession(tmp_path, "http://private-user:private-password@proxy.example:80").http_client()
    assert "private" not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.asyncio
@pytest.mark.local_port
async def test_socks_proxy_receives_authenticated_hostname_and_rejection_does_not_fall_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    observed: list[tuple[bytes, bytes]] = []

    async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            _version, count = await reader.readexactly(2)
            await reader.readexactly(count)
            writer.write(b"\x05\x02")
            await writer.drain()
            _version, length = await reader.readexactly(2)
            username = await reader.readexactly(length)
            length = (await reader.readexactly(1))[0]
            password = await reader.readexactly(length)
            observed.append((username, password))
            writer.write(b"\x01\x00")
            await writer.drain()
            version, command, _reserved, address_type = await reader.readexactly(4)
            if address_type == 3:
                length = (await reader.readexactly(1))[0]
                address = await reader.readexactly(length)
                port = await reader.readexactly(2)
                observed.append((bytes((version, command, address_type)), address + port))
            writer.write(b"\x05\x04\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    monkeypatch.setenv("NO_PROXY", "*")
    async with await asyncio.start_server(accept, "127.0.0.1", 0) as proxy:
        port = proxy.sockets[0].getsockname()[1]
        session = SubscriptionSession(tmp_path, f"socks5h://test-user:test-password@127.0.0.1:{port}")
        async with session.http_client() as client, asyncio.timeout(5):
            with pytest.raises(httpx.ProxyError):
                await client.get("https://must-not-resolve.test/")
    assert observed == [(b"test-user", b"test-password"), (b"\x05\x01\x03", b"must-not-resolve.test\x01\xbb")]
