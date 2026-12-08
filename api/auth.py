from functools import wraps
from urllib.parse import urlparse

import jwt
from flask import current_app, g, jsonify, request
from jwt import PyJWKClient


def validate_oidc_config(issuer, audience):
    if not isinstance(issuer, str):
        raise ValueError("OIDC_ISSUER is required")
    parsed = urlparse(issuer)
    if (parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment
            or parsed.username or parsed.password or issuer.endswith("/")):
        raise ValueError("OIDC_ISSUER must be an HTTPS issuer URL without a trailing slash")
    if not isinstance(audience, str) or not audience.strip():
        raise ValueError("OIDC_AUDIENCE is required")


def require_identity(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or len(parts[1]) > 16384:
            return jsonify(error="authentication required"), 401
        token = parts[1]
        try:
            signing_key = current_app.extensions["jwks"].get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, signing_key.key, algorithms=["RS256"],
                issuer=current_app.config["OIDC_ISSUER"],
                audience=current_app.config["OIDC_AUDIENCE"],
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            subject = claims["sub"]
            realm = claims.get("realm_access", {})
            if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
                raise ValueError("invalid subject")
            if not isinstance(realm, dict) or not isinstance(realm.get("roles", []), list):
                raise ValueError("invalid roles")
            roles = realm.get("roles", [])
            if not all(isinstance(role, str) for role in roles):
                raise ValueError("invalid roles")
            g.subject = subject
            g.roles = set(roles)
            department = claims.get("department_id")
            g.department_id = int(department) if (
                isinstance(department, (int, str)) and not isinstance(department, bool)
                and str(department).isascii() and str(department).isdigit()
                and 0 < int(department) <= 2147483647
            ) else None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, OSError):
            return jsonify(error="invalid bearer token"), 401
        return fn(*args, **kwargs)
    return wrapped


def can_read(department_id):
    return bool({"hr", "finance"} & g.roles) or (
        "manager" in g.roles and g.department_id == department_id
    )


def can_manage(department_id):
    return "manager" in g.roles and g.department_id == department_id


def make_jwks_client(issuer):
    return PyJWKClient(issuer + "/protocol/openid-connect/certs", timeout=5)
