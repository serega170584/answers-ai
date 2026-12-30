class LLMError(Exception):
    """Базовая ошибка при обращении к модели.

    `reason` нужен только для логов и трейсов, клиенту он не возвращается.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    def __str__(self) -> str:
        # Langfuse записывает str(e) в status_message спана, поэтому тип ошибки включён сюда.
        return f"{type(self).__name__}: {self.reason}"


class LLMUnavailable(LLMError):
    """Модель недоступна: нет соединения, таймаут, ответ 5xx или 404."""


class LLMBadResponse(LLMError):
    """Модель ответила, но результат непригоден."""


class AuthError(Exception):
    """Базовая ошибка аутентификации.

    `reason` нужен только для логов, клиенту он не возвращается. Сам токен в причину
    не попадает.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    def __str__(self) -> str:
        return f"{type(self).__name__}: {self.reason}"


class TokenExpired(AuthError):
    """Срок действия токена истёк."""


class InvalidToken(AuthError):
    """Токен недействителен: подпись, алгоритм, издатель, аудитория, поля или формат."""
