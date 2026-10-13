"""A real loopback HTTP server and SDK client, without containers or browsers."""
import socket
import json
import threading
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import httpx
import pytest
import uvicorn
from datetime import datetime


async def test_real_http_client_submission_and_discovery(portal_db, token_for, proof_for, monkeypatch):
    from sevasetu import asgi
    from sevasetu.auth import oauth
    from sevasetu import portal
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12, 0))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    base_url = "http://127.0.0.1:%d" % port
    monkeypatch.setattr(oauth, "ISSUER", base_url)
    application = asgi.create_application()
    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port,
                            log_level="error", access_log=False, loop="asyncio"))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        async with httpx.AsyncClient() as client:
            assert (await client.get(base_url + "/")).status_code == 200
            response = await client.get(base_url + "/.well-known/oauth-protected-resource/mcp/citizen")
            assert response.json()["resource"] == base_url + "/mcp/citizen"
        mobile = "6000000201"
        document_id = proof_for(mobile)
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token_for("citizen", mobile)}) as http:
            async with streamable_http_client(base_url + "/mcp/citizen", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as client:
                    await client.initialize()
                    names = {tool.name for tool in (await client.list_tools()).tools}
                    assert names and all(name.startswith("citizen_") for name in names)
                    result = await client.call_tool("citizen_submit_application", {
                        "data": {"applicant_name": "Synthetic HTTP Citizen", "dob": "01/01/1950", "village": "Synthetic Village",
                                 "block": "Sonari", "bank_account": "123456789012", "ifsc": "SBIN0003077"},
                        "document_id": document_id, "declaration_confirmed": True})
                    payload = result.structuredContent or json.loads(result.content[0].text)
                    assert payload["ok"] is True
                    application_id = payload["application_id"]
                    status = await client.call_tool("citizen_application_status", {"application_id": application_id})
                    status_payload = status.structuredContent or json.loads(status.content[0].text)
                    assert status_payload["application"]["status"] == "PENDING"
        assert portal_db.query("SELECT status FROM applications WHERE mobile=%s", (mobile,)) == [{"status": "PENDING"}]
    finally:
        server.should_exit = True
        worker.join(timeout=10)
        listener.close()
        assert not worker.is_alive()
