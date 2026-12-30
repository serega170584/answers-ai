"""Выпуск JWT для локальной разработки.

Подписывает токен приватным ключом из `.keys/jwt_private.pem` и печатает в стандартный
вывод только токен. Все сообщения об ошибках идут в стандартный поток ошибок.

Скрипт не входит в пакет сервиса, не пишет в файлы и не обращается к сети.
Использовать его можно только для разработки: в продакшене токены выпускает внешняя сторона.
"""

import argparse
import sys
import time
from pathlib import Path

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from pydantic import ValidationError

from answers_ai.config import JwtSettings
from answers_ai.domain.identity import validate_user_id

ALGORITHM = "RS256"
DEFAULT_SUB = "dev-user"
DEFAULT_TTL_SECONDS = 3600
DEFAULT_KEY_PATH = Path(".keys/jwt_private.pem")


class TokenError(Exception):
    """Ошибка выпуска токена. Текст предназначен для разработчика и не содержит секретов."""


def load_private_key(path: Path) -> RSAPrivateKey:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise TokenError(
            f"Файл приватного ключа не найден: {path}. Создайте ключи командой `make jwt-keys`."
        ) from None
    except OSError:
        raise TokenError(f"Не удалось прочитать файл приватного ключа: {path}") from None

    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        # Причину не выводим: в сообщениях библиотеки может быть фрагмент файла.
        raise TokenError(
            f"Файл {path} не содержит приватный ключ в формате PEM "
            "(без пароля). Публичный ключ для выпуска токена не подходит."
        ) from None

    if not isinstance(key, RSAPrivateKey):
        raise TokenError(f"Файл {path} содержит не RSA-ключ: для алгоритма {ALGORITHM} нужен RSA.")
    return key


def issue_token(sub: str, ttl: int, key: RSAPrivateKey, issuer: str, audience: str) -> str:
    try:
        validate_user_id(sub)
    except ValueError as exc:
        raise TokenError(f"Недопустимое значение --sub: {exc}") from None
    if ttl <= 0:
        raise TokenError("--ttl должен быть положительным числом секунд")

    now = int(time.time())
    claims = {"sub": sub, "iss": issuer, "aud": audience, "iat": now, "exp": now + ttl}
    return jwt.encode(claims, key, algorithm=ALGORITHM)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Выпуск JWT для локальной разработки.")
    parser.add_argument("--sub", default=DEFAULT_SUB, help="идентификатор пользователя")
    parser.add_argument(
        "--ttl", type=int, default=DEFAULT_TTL_SECONDS, help="срок жизни токена в секундах"
    )
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY_PATH, help="приватный ключ (PEM)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = JwtSettings()
        key = load_private_key(args.key)
        token = issue_token(args.sub, args.ttl, key, settings.jwt_issuer, settings.jwt_audience)
    except ValidationError as exc:
        print(
            f"Ошибка настроек JWT: {exc.error_count()} проблем(ы), проверьте JWT_* в окружении",
            file=sys.stderr,
        )
        return 1
    except TokenError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
