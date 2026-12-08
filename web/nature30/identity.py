import time
import math
from urllib.parse import urlparse

import requests
from authlib.integrations.flask_client import OAuth
from authlib.integrations.requests_client import OAuth2Session
from flask import current_app, session


class IdentityError(Exception):
    pass


class DirectOAuth2Session(OAuth2Session):
    def request(self, method, url, **kwargs):
        kwargs["allow_redirects"] = False
        response = super().request(method, url, **kwargs)
        if 300 <= response.status_code < 400:
            raise requests.HTTPError("Unexpected identity provider redirect")
        return response


def _same_origin_https(url, issuer):
    target, origin = urlparse(url), urlparse(issuer)
    return (target.scheme == "https" and target.hostname == origin.hostname
            and target.port == origin.port and not target.username
            and not target.password and not target.fragment)


def provider():
    app = current_app
    cached = app.extensions.get("nature30_oidc")
    if cached:
        return cached
    issuer = app.config["OIDC_ISSUER"]
    try:
        response = requests.get(issuer + "/.well-known/openid-configuration", timeout=5, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200 or len(response.content) > 1024 * 1024:
            raise IdentityError()
        metadata = response.json()
        if metadata.get("issuer") != issuer:
            raise IdentityError()
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not isinstance(metadata.get(key), str) or not _same_origin_https(metadata[key], issuer):
                raise IdentityError()
        if "RS256" not in metadata.get("id_token_signing_alg_values_supported", []):
            raise IdentityError()
        if "S256" not in metadata.get("code_challenge_methods_supported", []):
            raise IdentityError()
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        raise IdentityError() from exc
    # Restrict verification to the asymmetric Keycloak algorithm expected here.
    metadata["id_token_signing_alg_values_supported"] = ["RS256"]
    oauth = OAuth(app)
    client = oauth.register(
        name="keycloak",
        client_id=app.config["OIDC_CLIENT_ID"],
        client_secret=app.config.get("OIDC_CLIENT_SECRET") or None,
        client_kwargs={
            "scope": "openid",
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_basic" if app.config.get("OIDC_CLIENT_SECRET") else "none",
            "default_timeout": 5,
        },
        **metadata,
    )
    client.client_cls = DirectOAuth2Session
    app.extensions["nature30_oidc"] = client
    return client


def establish_session(token):
    userinfo = token.get("userinfo")
    access = token.get("access_token")
    expiry = token.get("expires_at")
    if not isinstance(userinfo, dict) or not userinfo.get("sub") or not isinstance(access, str) or not access:
        raise IdentityError()
    if isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or not math.isfinite(expiry) or expiry <= time.time():
        raise IdentityError()
    session.clear()
    session.rotate()
    session["access_token"] = access
    session["expires_at"] = expiry
    session.permanent = True
