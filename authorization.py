import os
import re
from pathlib import Path

import jwt
from principal import MAX_DEPARTMENTS, Principal, department_key
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings


class Verifier:
    def __init__(self):
        self.issuer = os.environ["WORKPLACE_ISSUER"]
        self.max_lifetime = int(os.getenv("WORKPLACE_MAX_TOKEN_SECONDS", "3600"))
        if not 1 <= self.max_lifetime <= 86400:
            raise ValueError("Invalid maximum token lifetime")
        self.resource = os.environ["WORKPLACE_RESOURCE"]
        self.settings = AuthSettings(
            issuer_url=self.issuer, resource_server_url=self.resource,
            required_scopes=["workplace:read"], validate_token_resource=True,
        )
        issuer = self.settings.issuer_url
        resource = self.settings.resource_server_url
        if (issuer.scheme != "https" or str(issuer) != self.issuer or resource.path != "/mcp"
                or (resource.scheme != "https" and resource.host != "127.0.0.1")
                or any(u.query or u.fragment or u.username or u.password for u in (issuer, resource))
                or str(resource) != self.resource):
            raise ValueError("Invalid issuer or MCP resource URL")
        self.key = load_pem_public_key(Path(os.environ["WORKPLACE_PUBLIC_KEY"]).read_bytes())
        if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
            raise ValueError("Expected RSA public key of at least 2048 bits")

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            if len(token) > 16384:
                return None
            typ = jwt.get_unverified_header(token).get("typ")
            if not isinstance(typ, str) or not typ.isascii() or typ.lower() not in {"at+jwt", "application/at+jwt"}:
                return None
            claims = jwt.decode(
                token, self.key, algorithms=["RS256"], audience=self.resource,
                issuer=self.issuer, options={"require": ["exp", "iat", "sub", "client_id", "scope"]},
            )
            for field, limit in (("sub", 128), ("client_id", 128), ("scope", 1024)):
                value = claims[field]
                if (not isinstance(value, str) or not value or not value.isprintable()
                        or len(value) > limit or value != value.strip()):
                    return None
            if not re.fullmatch(r'[!#-\[\]-~]+(?: [!#-\[\]-~]+)*', claims["scope"]):
                return None
            if any(type(claims[k]) is not int for k in ("exp", "iat", "nbf") if k in claims):
                return None
            if not 0 < claims["exp"] - claims["iat"] <= self.max_lifetime:
                return None
            audiences = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
            if audiences != [self.resource]:
                return None
            departments = claims.get("departments", [])
            admin = claims.get("workplace_admin", False)
            if (type(admin) is not bool or not isinstance(departments, list)
                    or len(departments) > MAX_DEPARTMENTS):
                return None
            departments = [department_key(d) for d in departments]
            return AccessToken(
                claims={"departments": departments, "workplace_admin": admin},
                token=token, subject=claims["sub"], client_id=claims["client_id"],
                resource=self.resource, scopes=claims["scope"].split(" "), expires_at=claims["exp"],
            )
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError, RecursionError):
            return None


def identity(http):
    if http:
        token = get_access_token()
        if not token or not token.subject or token.claims is None:
            raise PermissionError("Authenticated identity required")
        return Principal(token.subject, frozenset(token.scopes),
                         frozenset(token.claims["departments"]), token.claims["workplace_admin"])

    role = os.getenv("WORKPLACE_ROLE", "requester")
    actions = {
        "reader": set(),
        "proposer": {"request"},
        "requester": {"request", "cancel"},
        "approver": {"approve"},
        "operator": {"execute", "cancel"},
        "admin": {"request", "approve", "execute", "cancel"},
    }
    if role not in actions:
        raise PermissionError("Invalid demo role")
    scopes = {"workplace:read"} | {f"allocation:{action}" for action in actions[role]}
    raw = os.getenv("WORKPLACE_DEPARTMENTS", "engineering")
    departments = raw.split(",") if raw else []
    if len(departments) > MAX_DEPARTMENTS:
        raise ValueError("Too many departments")
    return Principal(os.getenv("WORKPLACE_ACTOR", "demo-requester"), frozenset(scopes),
                     frozenset(departments), role == "admin", "demo")
