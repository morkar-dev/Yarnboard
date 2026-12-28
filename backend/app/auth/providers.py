"""
The outside accounts people can sign in with: Google, Apple and Microsoft.

This file only talks to them (OpenID Connect, authorization code flow). What
a sign-in means for a Yarnboard account is decided in social.py.

A provider is offered only when all its environment variables are set, so
each can be switched on separately, per service (see README's "Sign in with
Google, Apple and Microsoft").

Only the account id, the email address and the full name are read from what
a provider sends. The rest, such as Google's photo link, is dropped here.
"""

import json
import os
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import jwt
import requests

REQUEST_TIMEOUT_SECONDS = 10
FULL_NAME_MAX_LENGTH = 120
CLOCK_SKEW_SECONDS = 120

# Every personal Microsoft account is in this one tenant.
_MICROSOFT_PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
# Addresses only Microsoft hands out. Its docs say the email in its tokens
# "isn't guaranteed to be correct", so for any other domain the person has
# to follow a link we email them, as in a password sign-up.
_MICROSOFT_EMAIL_DOMAINS = {"outlook.com", "hotmail.com", "live.com", "msn.com"}


class ProviderError(Exception):
    """The provider's answer can't be used. The message is for our log: it
    never holds a token or anything about the person."""


@dataclass(frozen=True)
class Profile:
    """Who signed in. `email_verified`: the provider vouches that the
    address is theirs."""

    provider: str
    subject: str
    email: str
    email_verified: bool
    full_name: str


@dataclass(frozen=True)
class Provider:
    name: str
    authorize_url: str
    token_url: str
    issuers: tuple[str, ...]
    scope: str
    env_vars: tuple[str, ...]
    # Apple answers with a cross-site POST when asked for a name or email.
    form_post: bool = False
    pkce: bool = True

    @property
    def configured(self) -> bool:
        return all(os.environ.get(name, "").strip() for name in self.env_vars)

    @property
    def client_id(self) -> str:
        return os.environ[f"{self.name.upper()}_CLIENT_ID"].strip()

    def client_secret(self) -> str:
        if self.name == "apple":
            return _apple_client_secret(self.client_id)
        return os.environ[f"{self.name.upper()}_CLIENT_SECRET"].strip()


PROVIDERS = {
    provider.name: provider
    for provider in (
        Provider(
            name="google",
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            issuers=("https://accounts.google.com", "accounts.google.com"),
            scope="openid email profile",
            env_vars=("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
        ),
        Provider(
            name="apple",
            authorize_url="https://appleid.apple.com/auth/authorize",
            token_url="https://appleid.apple.com/auth/token",
            issuers=("https://appleid.apple.com",),
            scope="name email",
            env_vars=("APPLE_CLIENT_ID", "APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"),
            form_post=True,
            pkce=False,
        ),
        # "consumers" is personal accounts only. In a work or school account
        # the organization's admin can put any address in the email field.
        Provider(
            name="microsoft",
            authorize_url="https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize",
            token_url="https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
            issuers=(f"https://login.microsoftonline.com/{_MICROSOFT_PERSONAL_TENANT}/v2.0",),
            scope="openid email profile",
            env_vars=("MICROSOFT_CLIENT_ID", "MICROSOFT_CLIENT_SECRET"),
        ),
    )
}


def configured_providers() -> list[str]:
    return [name for name, provider in PROVIDERS.items() if provider.configured]


def _apple_client_secret(client_id: str) -> str:
    """Apple has no fixed secret: it's a short-lived token signed with the
    private key from the developer account."""
    now = int(time.time())
    # A key pasted on one line has "\n" written out.
    key = os.environ["APPLE_PRIVATE_KEY"].strip().replace("\\n", "\n")
    try:
        return jwt.encode(
            {
                "iss": os.environ["APPLE_TEAM_ID"].strip(),
                "iat": now,
                "exp": now + 300,
                "aud": "https://appleid.apple.com",
                "sub": client_id,
            },
            key,
            algorithm="ES256",
            headers={"kid": os.environ["APPLE_KEY_ID"].strip()},
        )
    except (ValueError, TypeError, jwt.PyJWTError):
        # "from None": the original error could quote the key.
        raise ProviderError("APPLE_PRIVATE_KEY can't be read as a private key") from None


def authorize_url(provider: Provider, redirect_uri: str, state: str, nonce: str, challenge: str) -> str:
    params = {
        "client_id": provider.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": provider.scope,
        "state": state,
        "nonce": nonce,
    }
    if provider.form_post:
        params["response_mode"] = "form_post"
    else:
        # Lets someone with several accounts pick one.
        params["prompt"] = "select_account"
    if provider.pkce:
        params["code_challenge"] = challenge
        params["code_challenge_method"] = "S256"
    return f"{provider.authorize_url}?{urlencode(params)}"


def fetch_profile(
    provider: Provider, code: str, redirect_uri: str, nonce: str, verifier: str, apple_user: str = ""
) -> Profile:
    """Trade the one-time code for the person's details. `apple_user` is the
    form field in which Apple sends the name, on the first sign-in only."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": provider.client_id,
        "client_secret": provider.client_secret(),
    }
    if provider.pkce:
        data["code_verifier"] = verifier
    try:
        response = requests.post(provider.token_url, data=data, timeout=REQUEST_TIMEOUT_SECONDS)
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ProviderError(f"token request failed: {type(exc).__name__}") from None
    if not isinstance(body, dict):
        raise ProviderError("token response isn't an object")
    if not response.ok:
        # A fixed code such as invalid_client, which says what to fix.
        raise ProviderError(f"token request refused: {response.status_code} {str(body.get('error'))[:60]}")

    claims = _checked_claims(provider, body.get("id_token"), nonce)
    email = str(claims.get("email") or "").strip().lower()
    name = _apple_name(apple_user) if provider.name == "apple" else claims.get("name")
    return Profile(
        provider=provider.name,
        subject=str(claims["sub"]),
        email=email,
        email_verified=_vouches_for_email(provider, claims, email),
        full_name=clean_name(name),
    )


def _checked_claims(provider: Provider, id_token, nonce: str) -> dict:
    """The ID token's contents, once it's known to be for us, current, and
    from this very sign-in. Its signature isn't checked: it came straight
    from the provider over HTTPS, which OpenID Connect Core 3.1.3.7 accepts
    instead. Never use this on a token that came through the browser."""
    try:
        claims = jwt.decode(id_token, options={"verify_signature": False})
    except (jwt.PyJWTError, TypeError):
        raise ProviderError("no readable ID token") from None
    audience = claims.get("aud")
    if provider.client_id not in (audience if isinstance(audience, list) else [audience]):
        raise ProviderError("ID token is for another app")
    if claims.get("iss") not in provider.issuers:
        raise ProviderError("ID token has an unexpected issuer")
    expires = claims.get("exp")
    if not isinstance(expires, (int, float)) or expires + CLOCK_SKEW_SECONDS < time.time():
        raise ProviderError("ID token has expired")
    if claims.get("nonce") != nonce:
        raise ProviderError("ID token is from another sign-in")
    if not claims.get("sub"):
        raise ProviderError("ID token has no account id")
    return claims


def _vouches_for_email(provider: Provider, claims: dict, email: str) -> bool:
    if provider.name == "microsoft":
        return email.rpartition("@")[2] in _MICROSOFT_EMAIL_DOMAINS
    # Apple sends this as either a boolean or a string.
    return claims.get("email_verified") in (True, "true")


def _apple_name(apple_user: str) -> str:
    try:
        name = json.loads(apple_user)["name"]
        return " ".join(str(name.get(part) or "") for part in ("firstName", "lastName"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


def clean_name(value) -> str:
    """One line of printable text. Names come from outside: Apple's even
    passes through the browser."""
    if not isinstance(value, str):
        return ""
    printable = "".join(c if c.isprintable() else " " for c in value)
    return " ".join(printable.split())[:FULL_NAME_MAX_LENGTH].strip()
