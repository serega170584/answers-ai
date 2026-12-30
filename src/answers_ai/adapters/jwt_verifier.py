from pathlib import Path

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from answers_ai.domain.errors import InvalidToken, TokenExpired
from answers_ai.domain.identity import validate_user_id
from answers_ai.domain.models import Principal

# Алгоритм и допуск по часам заданы в коде, а не настройками:
# конфигурацией нельзя ослабить проверку.
ALGORITHM = "RS256"
LEEWAY_SECONDS = 10
REQUIRED_CLAIMS = ["sub", "exp", "iss", "aud"]


class JwtKeyError(Exception):
    """Публичный ключ не удалось загрузить. Сообщение не содержит содержимое файла."""


def load_public_key(path: Path | str) -> RSAPublicKey:
    """Загружает публичный RSA-ключ из PEM-файла.

    Это единственное место, где сервис получает ключ: позже здесь можно подключить JWKS.
    Приватный ключ, ключи других типов и повреждённые файлы отклоняются.
    """
    path = Path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise JwtKeyError(
            f"Файл публичного ключа не найден: {path}. Создайте ключи командой `make jwt-keys`."
        ) from None
    except OSError as exc:
        raise JwtKeyError(f"Не удалось прочитать файл публичного ключа: {path}") from exc

    try:
        key = serialization.load_pem_public_key(data)
    except (ValueError, UnsupportedAlgorithm):
        # Причину не пробрасываем: в сообщениях библиотеки может быть фрагмент файла.
        raise JwtKeyError(
            f"Файл {path} не содержит публичный ключ в формате PEM. "
            "Приватный ключ в настройках не принимается."
        ) from None

    if not isinstance(key, RSAPublicKey):
        raise JwtKeyError(f"Файл {path} содержит не RSA-ключ: для алгоритма {ALGORITHM} нужен RSA.")
    return key


class JwtVerifier:
    """Проверяет JWT публичным ключом и возвращает пользователя из поля `sub`."""

    def __init__(
        self,
        public_key: RSAPublicKey,
        issuer: str,
        audience: str,
        leeway: int = LEEWAY_SECONDS,
    ) -> None:
        self._public_key = public_key
        self._issuer = issuer
        self._audience = audience
        self._leeway = leeway

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self._public_key,
                algorithms=[ALGORITHM],
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": REQUIRED_CLAIMS},
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenExpired(type(exc).__name__) from exc
        except jwt.PyJWTError as exc:
            # Общий базовый класс PyJWT: любой сбой проверки токена даёт отказ, а не 500.
            raise InvalidToken(type(exc).__name__) from exc

        try:
            user_id = validate_user_id(claims["sub"])
        except ValueError as exc:
            raise InvalidToken("invalid_subject") from exc
        return Principal(user_id=user_id)
