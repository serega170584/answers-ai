MAX_USER_ID_LENGTH = 128


def validate_user_id(value: object) -> str:
    """Проверяет идентификатор пользователя и возвращает его без изменений.

    Правила общие для сервиса (поле `sub` токена) и для выпуска токенов. Langfuse принимает
    `user_id` только в US-ASCII, поэтому остальные символы отклоняются здесь.

    Сообщения об ошибках не содержат проверяемое значение: оно может попасть в логи.
    """
    if not isinstance(value, str):
        raise ValueError("Идентификатор пользователя должен быть строкой")
    if not value.strip():
        raise ValueError("Идентификатор пользователя не должен быть пустым")
    if value != value.strip():
        raise ValueError(
            "Идентификатор пользователя не должен начинаться или заканчиваться пробелом"
        )
    if len(value) > MAX_USER_ID_LENGTH:
        raise ValueError(f"Идентификатор пользователя длиннее {MAX_USER_ID_LENGTH} символов")
    if not value.isascii():
        raise ValueError("Идентификатор пользователя должен состоять только из символов US-ASCII")
    if not value.isprintable():
        raise ValueError("Идентификатор пользователя содержит управляющие символы")
    return value
