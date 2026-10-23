"""Shared MCP resource authorization and safe tool errors."""
import functools
import inspect
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
import anyio
import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.types import CallToolResult, TextContent
from sevasetu import portal
from sevasetu.auth import oauth, officers
from sevasetu.database.connection import transaction
from sevasetu.errors import ServiceError as ToolError

@dataclass(frozen=True)
class Principal:
    subject: str
    role: str
    identity: str

class PortalAccessToken(AccessToken):
    subject: str
    role: str

def enabled_blocks():
    blocks = tuple((x.strip() for x in os.getenv('MCP_ENABLED_BLOCKS', 'Sonari,Rajapara').split(',') if x.strip()))
    if not blocks or any((b not in portal.BLOCKS for b in blocks)):
        raise RuntimeError('MCP_ENABLED_BLOCKS must name valid portal blocks')
    return blocks

class PortalTokenVerifier:

    def __init__(self, role, audience):
        self.role, self.audience = (role, audience)

    async def verify_token(self, token):

        def verify():
            try:
                claims = oauth.verify_token(token, self.audience)
                if not claims or any((k not in claims for k in ('iss', 'aud', 'exp', 'iat', 'jti', 'sub', 'role', 'scope', 'client_id'))):
                    return None
                if claims['role'] != self.role or claims['scope'].split() != [self.role]:
                    return None
                if claims['aud'] != self.audience:
                    return None
                subject = claims['sub']
                if not isinstance(subject, str) or not subject.startswith(self.role + ':'):
                    return None
                identity = subject.split(':', 1)[1]
                if self.role == 'citizen' and (not re.fullmatch('[0-9]{10}', identity)):
                    return None
                if self.role == 'officer' and officers.lookup(identity) is None:
                    return None
                if claims.get('session_ends', claims['exp']) < claims['exp']:
                    return None
                if claims.get('kind') == 'program':
                    with transaction() as (_, cur):
                        cur.execute('SELECT 1 FROM oauth_program_tokens WHERE jti = %s AND revoked_at IS NULL AND expires_at > %s', (claims['jti'], datetime.now()))
                        if not cur.fetchone():
                            return None
                elif claims.get('kind') == 'access':
                    # Sign-out, connected-app revocation and refresh replay end the
                    # grant family; its access tokens stop working immediately.
                    if not isinstance(claims.get('gid'), str):
                        return None
                    with transaction() as (_, cur):
                        cur.execute('SELECT 1 FROM oauth_refresh_tokens WHERE grant_id = %s AND revoked_at IS NULL AND expires_at > %s', (claims['gid'], datetime.now()))
                        if not cur.fetchone():
                            return None
                else:
                    return None
                return PortalAccessToken(token=token, client_id=claims['client_id'], scopes=[self.role], expires_at=claims['exp'], resource=self.audience, subject=subject, role=self.role)
            except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
                return None
            except Exception:
                logging.getLogger("sevasetu.mcp").error('MCP token verification unavailable')
                return None
        return await anyio.to_thread.run_sync(verify)

def current_principal(role):
    token = get_access_token()
    if not isinstance(token, PortalAccessToken) or token.role != role or role not in token.scopes:
        raise ToolError('forbidden', 'This tool requires a signed-in ' + role + '.')
    return Principal(token.subject, token.role, token.subject.split(':', 1)[1])

def sdk_tool(function):
    """Adapt a safe tool for the MCP SDK.

    Portal I/O runs in a worker thread so one slow query cannot stall the shared
    event loop (the SDK calls synchronous tools inline). Failures keep their
    structured error but are flagged isError so clients cannot mistake them for
    success. The wrapped signature, and so the input schema, is unchanged.
    """
    @functools.wraps(function)
    async def run(*args, **kwargs):
        result = await anyio.to_thread.run_sync(functools.partial(function, *args, **kwargs))
        if isinstance(result, dict) and result.get('ok') is False:
            return CallToolResult(content=[TextContent(type='text', text=json.dumps(result))],
                                  structuredContent=result, isError=True)
        return result
    return run

def safe_tool(function):

    def failure(exc):
        if isinstance(exc, ToolError):
            return {'ok': False, 'error': {'code': exc.code, 'message': exc.message}}
        logging.getLogger("sevasetu.mcp").error('MCP tool failed: %s', function.__name__)
        return {'ok': False, 'error': {'code': 'unavailable', 'message': 'The portal is temporarily unavailable. Please try again.'}}
    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def async_wrapped(*args, **kwargs):
            try:
                return await function(*args, **kwargs)
            except Exception as exc:
                return failure(exc)
        return async_wrapped

    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception as exc:
            return failure(exc)
    return wrapped


