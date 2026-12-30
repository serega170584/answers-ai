"""Вспомогательные функции для тестов JWT: сборка токенов, в том числе поддельных."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

import jwt

ISSUER = "answers-ai-test"
AUDIENCE = "answers-ai-test-audience"


def build_claims(
    *,
    sub: Any = "user-1",
    iss: Any = ISSUER,
    aud: Any = AUDIENCE,
    exp_in: int = 3600,
    nbf_in: int | None = None,
    drop: tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Поля токена. `exp_in` и `nbf_in` задаются в секундах относительно текущего времени."""
    now = int(time.time())
    claims: dict[str, Any] = {"sub": sub, "iss": iss, "aud": aud, "iat": now, "exp": now + exp_in}
    if nbf_in is not None:
        claims["nbf"] = now + nbf_in
    claims.update(extra or {})
    for name in drop:
        claims.pop(name, None)
    return claims


def build_token(
    key: Any,
    *,
    algorithm: str = "RS256",
    headers: dict[str, Any] | None = None,
    **claim_options: Any,
) -> str:
    return jwt.encode(build_claims(**claim_options), key, algorithm=algorithm, headers=headers)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def forge_hs256(claims: dict[str, Any], secret: bytes) -> str:
    """Токен HS256, собранный вручную: PyJWT отказывается подписывать HMAC ключом в формате PEM."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(signature)}"


def forge_unsigned(claims: dict[str, Any]) -> str:
    """Токен с `alg=none` и пустой подписью."""
    return jwt.encode(claims, None, algorithm="none")


def raw_token(header: Any, payload: Any, signature: str = "c2ln") -> str:
    """Токен из произвольных JSON-значений заголовка и тела (для проверки нестандартных форм)."""
    return f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}.{signature}"
