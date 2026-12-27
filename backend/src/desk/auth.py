"""Sign-in. Cognito on AWS; a local signer on a laptop. Both give the same small User."""
import asyncio
import functools
import time
from dataclasses import dataclass

import jwt

from desk import config

PERSONAS = {
    # username: (name, shop, customer id, role)
    "maya": ("Maya Rao", "northwind", "maya", "customer"),
    "leo": ("Leo Martins", "bluebell", "leo", "customer"),
    "sam": ("Sam (Northwind support)", "northwind", "sam", "staff"),
    "priya": ("Priya (Bluebell support)", "bluebell", "priya", "staff"),
}


@dataclass(frozen=True)
class User:
    username: str
    name: str
    shop: str
    id: str
    role: str


def _local_secret() -> str:
    return config.secret("AUTH_SECRET")


def _user(username: str) -> User:
    name, shop, uid, role = PERSONAS[username]
    return User(username, name, shop, uid, role)


@functools.cache
def _cognito():
    import boto3
    return boto3.client("cognito-idp", region_name=config.AWS_REGION)


def _cognito_login(username: str) -> str:
    reply = _cognito().admin_initiate_auth(
        UserPoolId=config.COGNITO_USER_POOL_ID, ClientId=config.COGNITO_CLIENT_ID, AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": username, "PASSWORD": config.env("DEMO_PASSWORD")})
    return reply["AuthenticationResult"]["IdToken"]


async def demo_login(persona: str) -> str:
    if persona not in PERSONAS:
        raise KeyError(persona)
    if config.AUTH_MODE == "cognito":
        return await asyncio.to_thread(_cognito_login, persona)
    return jwt.encode({"sub": persona, "exp": int(time.time()) + 8 * 3600}, _local_secret(), algorithm="HS256")


def _issuer() -> str:
    return f"https://cognito-idp.{config.AWS_REGION}.amazonaws.com/{config.COGNITO_USER_POOL_ID}"


@functools.cache
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{_issuer()}/.well-known/jwks.json", cache_keys=True)


def _verify_cognito(token: str) -> User:
    key = _jwks().get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=config.COGNITO_CLIENT_ID, issuer=_issuer(),
                        options={"require": ["exp"]})
    if claims.get("token_use") != "id":
        raise jwt.InvalidTokenError("not an id token")
    username = claims["cognito:username"]
    return User(username, claims.get("name", username), claims["custom:shop"], claims["custom:who"], claims["custom:role"])


async def verify(token: str) -> User:
    if config.AUTH_MODE == "cognito":
        return await asyncio.to_thread(_verify_cognito, token)
    claims = jwt.decode(token, _local_secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]})
    return _user(claims["sub"])
