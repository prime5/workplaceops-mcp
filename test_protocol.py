import asyncio
import json
import socket
import sys
import time
from contextlib import asynccontextmanager

import httpx
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from server import create_server

URL = "http://127.0.0.1:8000/mcp"
ISSUER = "https://issuer.example/oauth"
ARGS = dict(office=" fREMONT ", start=" 2027-01-01 ", end="2027-01-03",
            floor=1, zone=" a ", amenity=" Standing ")
REQUEST = dict(**ARGS, department=" Engineering ", count=3)
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def signer(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "public.pem"
    path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    for name, value in dict(DB=tmp_path / "http.db", PUBLIC_KEY=path, ISSUER=ISSUER,
                            RESOURCE=URL, ROLE="operator").items():
        monkeypatch.setenv("WORKPLACE_" + name, str(value))

    def sign(sub="alice", scope="workplace:read", typ="at+jwt", signing_key=key, **changes):
        now = int(time.time())
        claims = dict(sub=sub, scope=scope, iss=ISSUER, aud=URL, client_id="test",
                      exp=now+120, iat=now)
        return jwt.encode(claims | changes, signing_key, algorithm="RS256", headers={"typ": typ})

    return sign


@pytest.fixture
def service(signer):
    return create_server(http=True).streamable_http_app(), signer


@asynccontextmanager
async def session(app, token):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 headers={"Authorization": f"Bearer {token}"}) as client:
        async with streamable_http_client(URL, http_client=client) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                yield s


async def test_stdio(tmp_path):
    params = StdioServerParameters(command=sys.executable, args=["server.py"],
                                   env={"WORKPLACE_DB": str(tmp_path / "local.db")})
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        assert (await s.initialize()).serverInfo.name == "WorkplaceOps"
        tools = {t.name: t.annotations for t in (await s.list_tools()).tools}
        assert len(tools) == 8 and all(a.openWorldHint is False for a in tools.values())
        assert tools["get_office_layout"].readOnlyHint
        assert not tools["request_allocation"].idempotentHint
        assert tools["cancel_allocation"].destructiveHint
        assert (await s.list_prompts()).prompts[0].name == "plan_onboarding"
        assert (await s.read_resource("workplace://policies/allocation")).contents
        result = await s.call_tool("search_available_desks", ARGS)
        assert len(result.structuredContent["result"]) == 5
        assert (await s.call_tool("request_allocation", REQUEST | {"count": True})).isError


async def test_bearer_errors(service):
    app, sign = service
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        for invalid in [None, "bad", sign(exp=1), sign(aud="other"), sign(iss="other"),
                        sign(typ="JWT"), sign(signing_key=other), sign(sub=""), sign(nbf=4102444800)]:
            headers = {"Authorization": f"Bearer {invalid}"} if invalid else {}
            response = await client.post(URL, headers=headers)
            assert response.status_code == 401
            assert "resource_metadata" in response.headers["www-authenticate"]
        metadata = await client.get(URL.replace("/mcp", "/.well-known/oauth-protected-resource/mcp"))
        assert metadata.json()["resource"] == URL
        response = await client.post(URL, headers={"Authorization": "Bearer " + sign(scope="allocation:request")})
        assert response.status_code == 403


async def test_http_workflow(service):
    app, sign = service
    async with app.router.lifespan_context(app):
        async with session(app, sign()) as s:
            layout = await s.call_tool("get_office_layout", {"office": " san  Francisco ", "floor": 1})
            assert sum(r["capacity"] for r in layout.structuredContent["result"]) == 20
            assert (await s.call_tool("request_allocation", REQUEST)).isError
        async with session(app, sign(scope="workplace:read allocation:request allocation:approve")) as s:
            result = await s.call_tool("request_allocation", REQUEST)
            assert not result.isError, result.content
            args = {"allocation_id": json.loads(result.content[0].text)["id"]}
            assert (await s.call_tool("approve_allocation", args)).isError
        async with session(app, sign("eve", "workplace:read allocation:cancel")) as s:
            for name in ("get_allocation_status", "execute_allocation", "cancel_allocation"):
                assert (await s.call_tool(name, args)).isError
        async with session(app, sign("bob", "workplace:read allocation:approve")) as s:
            assert json.loads((await s.call_tool("approve_allocation", args)).content[0].text)["status"] == "approved"
        async with session(app, sign("ops", "workplace:read allocation:execute allocation:cancel")) as s:
            assert json.loads((await s.call_tool("execute_allocation", args)).content[0].text)["status"] == "active"
            assert json.loads((await s.call_tool("cancel_allocation", args)).content[0].text)["status"] == "cancelled"


async def test_http_requires_config(monkeypatch):
    monkeypatch.delenv("WORKPLACE_ISSUER", raising=False)
    with pytest.raises(KeyError, match="WORKPLACE_ISSUER"):
        create_server(http=True)


def test_default_databases_are_separate(signer, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("WORKPLACE_DB")
    create_server(http=True)
    assert (tmp_path / "workplace-http.db").exists()
    assert not (tmp_path / "workplace.db").exists()
    create_server(http=False)
    assert (tmp_path / "workplace.db").exists()


async def test_loopback_http(signer, monkeypatch):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
        monkeypatch.setenv("WORKPLACE_RESOURCE", url)
        app = create_server(http=True).streamable_http_app()
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        pytest.fail("HTTP server stopped during startup")
                    await asyncio.sleep(0.01)
                async with httpx.AsyncClient(trust_env=False) as client:
                    assert (await client.post(url)).status_code == 401
                    client.headers["Authorization"] = "Bearer " + signer(aud=url)
                    async with streamable_http_client(url, http_client=client) as (r, w, _):
                        async with ClientSession(r, w) as s:
                            assert (await s.initialize()).serverInfo.name == "WorkplaceOps"
                            assert len((await s.list_tools()).tools) == 8
                            desks = await s.call_tool("search_available_desks", ARGS)
                            assert len(desks.structuredContent["result"]) == 5
                            assert (await s.call_tool("request_allocation", REQUEST)).isError
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)
