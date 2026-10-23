"""Single public listener: Flask portal plus independent MCP resources."""
from contextlib import AsyncExitStack, asynccontextmanager
from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware.wsgi import WSGIMiddleware
from starlette.routing import Mount, Route
from pydantic import AnyHttpUrl

from sevasetu.web.application import app as portal_app
from sevasetu.auth import oauth
from sevasetu.mcp.common import PortalTokenVerifier, enabled_blocks
from sevasetu.mcp.citizen import INSTRUCTIONS as CITIZEN_INSTRUCTIONS, register_tools as citizen_tools
from sevasetu.mcp.officer import INSTRUCTIONS as OFFICER_INSTRUCTIONS, register_tools as officer_tools


def make_server(role, register, instructions):
    url = oauth.ISSUER + "/mcp/" + role
    parsed = urlparse(oauth.ISSUER)
    hosts = [parsed.netloc, "localhost:*", "127.0.0.1:*", "[::1]:*"]
    server = FastMCP("Sewa Setu " + role, instructions=instructions, stateless_http=True, json_response=True,
        streamable_http_path="/mcp/" + role,
        auth=AuthSettings(issuer_url=AnyHttpUrl(oauth.ISSUER),
            resource_server_url=AnyHttpUrl(url), required_scopes=[role], validate_token_resource=True),
        token_verifier=PortalTokenVerifier(role, url),
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
            allowed_hosts=hosts, allowed_origins=[oauth.ISSUER, "http://localhost:*", "http://127.0.0.1:*"]))
    register(server)
    return server


def create_application():
    enabled_blocks()  # Fail startup on invalid rollout settings.
    citizen_server = make_server("citizen", citizen_tools, CITIZEN_INSTRUCTIONS)
    officer_server = make_server("officer", officer_tools, OFFICER_INSTRUCTIONS)
    citizen_app = citizen_server.streamable_http_app()
    officer_app = officer_server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(citizen_server.session_manager.run())
            await stack.enter_async_context(officer_server.session_manager.run())
            yield

    # Each factory owns new one-shot SDK transport managers. Full paths retained
    # in child apps so canonical MCP URLs and metadata need no redirect.
    routes = []
    for role, child in (("citizen", citizen_app), ("officer", officer_app)):
        routes.append(Route("/mcp/" + role, endpoint=child))
        routes.append(Route("/.well-known/oauth-protected-resource/mcp/" + role, endpoint=child))
    routes.append(Mount("/", app=WSGIMiddleware(portal_app)))
    return Starlette(routes=routes, lifespan=lifespan)


application = create_application()
