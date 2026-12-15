import os
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings


class Verifier:
    def __init__(self):
        self.issuer = os.environ["WORKPLACE_ISSUER"]
        self.resource = os.environ["WORKPLACE_RESOURCE"]
        self.settings = AuthSettings(
            issuer_url=self.issuer, resource_server_url=self.resource,
            required_scopes=["workplace:read"], validate_token_resource=True,
        )
        issuer = self.settings.issuer_url
        resource = self.settings.resource_server_url
        if (issuer.scheme != "https" or resource.path != "/mcp"
                or (resource.scheme != "https" and resource.host != "127.0.0.1")
                or any(u.query or u.fragment or u.username or u.password for u in (issuer, resource))
                or str(resource) != self.resource):
            raise ValueError("Invalid issuer or MCP resource URL")
        self.key = load_pem_public_key(Path(os.environ["WORKPLACE_PUBLIC_KEY"]).read_bytes())
        if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
            raise ValueError("Expected RSA public key of at least 2048 bits")

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            if jwt.get_unverified_header(token).get("typ") != "at+jwt":
                return None
            claims = jwt.decode(
                token, self.key, algorithms=["RS256"], audience=self.resource,
                issuer=self.issuer, options={"require": ["exp", "iat", "sub", "client_id", "scope"]},
            )
            for field in ("sub", "client_id", "scope"):
                value = claims[field]
                if not isinstance(value, str) or not value.strip() or value != value.strip():
                    return None
            if any(type(claims[k]) is not int for k in ("exp", "iat")):
                return None
            return AccessToken(
                token=token, subject=claims["sub"], client_id=claims["client_id"],
                resource=self.resource, scopes=claims["scope"].split(" "), expires_at=claims["exp"],
            )
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            return None


def identity(http, scope):
    if not http:
        return os.getenv("WORKPLACE_ACTOR", "demo-requester"), os.getenv("WORKPLACE_ROLE", "requester")
    token = get_access_token()
    if not token or not token.subject or scope not in token.scopes:
        raise PermissionError(f"Required scope {scope}")
    role = "requester"
    if scope == "allocation:approve" or (scope == "workplace:read" and "allocation:approve" in token.scopes):
        role = "approver"
    elif "allocation:execute" in token.scopes:
        role = "operator"
    return token.subject, role
