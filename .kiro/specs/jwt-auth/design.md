# Дизайн: jwt-auth

## Обзор
`POST /v1/answer` перестаёт доверять заголовку `X-User-Id`. Пользователя определяет проверенный JWT из заголовка `Authorization: Bearer <token>`. Проверка вынесена за порт `TokenVerifier`, реализация использует PyJWT и публичный RSA-ключ. Use case `AnswerQuestion` не меняется: он получает `user_id` строкой, как раньше.

Выпуск токена для разработки (`make token`) и генерация ключей (`make jwt-keys`) лежат вне пакета сервиса.

## Архитектура

```mermaid
flowchart LR
  C[Клиент] -->|Authorization: Bearer| R[routes/answer.py]
  R --> D[dependencies.get_user_id]
  D -->|нет заголовка| E1[ApiError 401 missing_token]
  D --> V[[TokenVerifier]]
  V -.реализует.-> J[adapters/jwt_verifier: PyJWT]
  J --> K[(публичный ключ, .keys/jwt_public.pem)]
  V -->|TokenExpired, InvalidToken| E2[обработчики api/errors.py]
  D -->|user_id = sub| UC[AnswerQuestion]
  E1 --> RESP[401 + WWW-Authenticate]
  E2 --> RESP
```

### Последовательность
```mermaid
sequenceDiagram
  participant C as Клиент
  participant D as get_user_id
  participant V as JwtVerifier
  participant U as AnswerQuestion
  C->>D: POST /v1/answer, Authorization: Bearer <jwt>
  D->>D: есть ли токен схемы Bearer
  D->>V: verify(token)
  V->>V: подпись, RS256, exp, iss, aud, nbf, sub
  alt токен действителен
    V-->>D: Principal(user_id=sub)
    D->>U: execute(question, user_id)
    U-->>C: 200
  else отказ
    V-->>D: TokenExpired / InvalidToken
    D-->>C: 401 {"error": {...}} + WWW-Authenticate: Bearer
  end
```

Аутентификация выполняется до разбора тела: запрос без токена получает `401`, а не `422`, и неаутентифицированный клиент не видит подробности валидации. Это нужно подтвердить тестом, а не предполагать.

## Что показала проверка PyJWT 2.15.1 (временное окружение)

| Ситуация | Результат | Вывод для дизайна |
|---|---|---|
| Истёк на 5 с при допуске 10 с | принят | `leeway=10` работает и для `exp`, и для `nbf` |
| Истёк на 60 с | `ExpiredSignatureError` | отдельный код `token_expired` |
| `nbf` через 60 с | `ImmatureSignatureError` | `invalid_token` |
| Неверные `iss` и `aud` | `InvalidIssuerError`, `InvalidAudienceError` | `invalid_token` |
| `aud` списком, содержит нужный | принят | допустимо по стандарту |
| Нет `sub`, `exp`, `iss`, `aud` | `MissingRequiredClaimError` | параметр `options={"require": [...]}` |
| Подпись чужим ключом | `InvalidSignatureError` | `invalid_token` |
| `alg=none` | `InvalidAlgorithmError` | защищает параметр `algorithms=["RS256"]` |
| HS256 с обычным секретом | `InvalidAlgorithmError` | то же |
| **HS256, секрет равен публичному ключу** | **`InvalidKeyError`, не входит в `InvalidTokenError`** | ловить `jwt.PyJWTError`, иначе `500` |
| Мусор, пустая строка, две части | `DecodeError` | `invalid_token` |
| Приватный ключ как ключ проверки | сырой `AttributeError` | отсекать приватный ключ при загрузке |
| `sub` не строка | `InvalidSubjectError` | `invalid_token` |
| **`sub` равен пустой строке** | **принят** | нужна собственная проверка |

Загрузка ключа через `cryptography`: приватный ключ в роли публичного даёт `ValueError` (хорошо), мусор и пустой файл тоже `ValueError`, **EC-публичный ключ загружается без ошибки** (поэтому тип ключа проверяется отдельно).

## Компоненты

### Домен

**`domain/identity.py`** (новый). Правила идентификатора пользователя, одни для сервиса и для `make token`:
- `MAX_USER_ID_LENGTH = 128`.
- `validate_user_id(value) -> str`: значение должно быть строкой, непустым после `strip()`, не длиннее 128 символов и целиком в US-ASCII. Иначе `ValueError`.

**`domain/models.py`**: добавляется `Principal(user_id: str)`. Один пользователь, но объект оставлен для будущих ролей.

**`domain/errors.py`**: добавляются
- `AuthError(Exception)` с атрибутом `reason` (по образцу `LLMError`, `__str__` включает имя класса и причину);
- `TokenExpired(AuthError)` и `InvalidToken(AuthError)`.

**`domain/ports.py`**: добавляется порт `TokenVerifier.verify(token: str) -> Principal`. Метод синхронный: проверка подписи занимает миллисекунды, а FastAPI запускает синхронные зависимости в пуле потоков.

### Адаптер

**`adapters/jwt_verifier.py`** (новый)
- `load_public_key(path) -> RSAPublicKey`: единственное место загрузки ключа (сюда позже встанет JWKS). Читает PEM через `load_pem_public_key`. Ошибки превращаются в `JwtKeyError` с понятным сообщением без содержимого файла: файл не найден, не читается, не публичный ключ (в том числе приватный), не RSA.
- `JwtVerifier(public_key, issuer, audience, leeway=10)`:
  - вызывает `jwt.decode(token, key, algorithms=["RS256"], audience=..., issuer=..., leeway=10, options={"require": ["sub", "exp", "iss", "aud"]})`;
  - `ExpiredSignatureError` → `TokenExpired`;
  - любой другой `jwt.PyJWTError` (включая `InvalidKeyError`) → `InvalidToken`, `reason` равен имени класса исключения;
  - `sub` дополнительно проверяется через `validate_user_id`, при ошибке `InvalidToken("invalid_subject")`;
  - исходное исключение сохраняется как `__cause__`, текст токена в сообщениях не используется.

### Настройки (`config.py`)
Добавляется отдельный класс `JwtSettings`, не входящий в `Settings`: скрипт `make token` должен работать без ключей Langfuse и Ollama.

| Поле | Переменная | По умолчанию |
|---|---|---|
| `jwt_public_key_path` | `JWT_PUBLIC_KEY_PATH` | `.keys/jwt_public.pem` |
| `jwt_issuer` | `JWT_ISSUER` | `answers-ai-dev` |
| `jwt_audience` | `JWT_AUDIENCE` | `answers-ai` |

Читает окружение и `.env`, лишние переменные игнорирует. Допуск по часам (10 секунд) и алгоритм (RS256) заданы константами, а не настройками. Путь к ключу относительный и считается от каталога запуска (`answers-ai/`).

### API

**`api/errors.py`**
- `ApiError` получает необязательный параметр `headers`.
- Обработчики `TokenExpired` (`401`, `token_expired`) и `InvalidToken` (`401`, `invalid_token`): заголовок `WWW-Authenticate: Bearer`, общее сообщение, в лог warning с причиной (имя класса исключения), токен не логируется.

**`api/dependencies.py`**
- `HTTPBearer(auto_error=False)`: разбирает заголовок и добавляет в `/docs` кнопку Authorize. Если заголовок отсутствует, пуст или схема не `Bearer`, возвращает `None`.
- `get_user_id(credentials, verifier) -> str`: при `None` выбрасывает `ApiError(401, "missing_token", ..., headers={"WWW-Authenticate": "Bearer"})`, иначе вызывает `verifier.verify(...)` и возвращает `principal.user_id`.
- `get_token_verifier(request)` берёт верификатор из `app.state`.
- Заголовок `X-User-Id` больше не читается, константа длины уходит в `domain/identity.py`.

**`main.py` (`lifespan`)**: `JwtSettings()`, `load_public_key(...)`, `app.state.token_verifier = JwtVerifier(...)`. При проблемах с ключом запуск завершается с понятным сообщением (требование 6.3).

`/health` и `/ready` не зависят от `get_user_id` и остаются открытыми.

### Выпуск токена (`scripts/issue_token.py`, новый, вне пакета)
- Аргументы: `--sub` (по умолчанию `dev-user`), `--ttl` (по умолчанию 3600, должен быть больше нуля), `--key` (по умолчанию `.keys/jwt_private.pem`).
- Значения `iss` и `aud` берёт из `JwtSettings`, то есть из тех же `.env` и значений по умолчанию, что и сервис.
- Проверяет `--sub` через `validate_user_id` из домена, поля токена: `sub`, `iss`, `aud`, `iat`, `exp`.
- Подписывает RS256 приватным ключом, в стандартный вывод пишет только токен. Любые ошибки идут в стандартный поток ошибок с кодом выхода 1. Если ключа нет, подсказка: `make jwt-keys`.
- Не пишет в файлы и в сеть.
- `Makefile`: цель `token` с переменными `SUB` и `TTL`.

## Таблица отказов

| Ситуация | Источник | Статус | `code` |
|---|---|---|---|
| Нет заголовка, пустой, схема не `Bearer` | `get_user_id` | 401 | `missing_token` |
| Срок истёк | `TokenExpired` | 401 | `token_expired` |
| Подпись, алгоритм, `iss`, `aud`, `nbf`, нет поля, битый токен, плохой `sub` | `InvalidToken` | 401 | `invalid_token` |
| Неожиданная ошибка внутри верификатора | необработанное исключение | 500 | `internal_error` |

Во всех `401` заголовок `WWW-Authenticate: Bearer` и тело `{"error": {"code", "message"}}`. Сообщения общие: причина отказа, ожидаемые `iss` и `aud` и содержимое токена клиенту не возвращаются.

## Безопасность
- Принимается только RS256, список алгоритмов фиксирован в коде.
- Приватный ключ сервису не нужен и при загрузке отклоняется. Токены подписываются только скриптом разработки.
- Токен и заголовок `Authorization` не попадают в логи, трейсы и ответы. Langfuse заголовки не собирает, `user_id` в трейсе равен `sub`.
- Верификация идёт до use case, поэтому при отказе не выполняются поиск, вызов модели и создание трейса.
- Единая реализация правил `sub` (`validate_user_id`) исключает расхождение между выпуском и проверкой.

## Зависимости проекта
- Основные: `pyjwt[crypto]>=2.10` и явная `cryptography` (код импортирует её напрямую).
- `.env.example` дополняется именами `JWT_PUBLIC_KEY_PATH`, `JWT_ISSUER`, `JWT_AUDIENCE`.

## Стратегия тестирования

| Файл | Что проверяем |
|---|---|
| `tests/conftest.py` | Фикстуры: пара RSA-ключей на сессию (генерируется в тесте, `.keys/` не используется), фабрика токенов, готовые заголовки |
| `tests/domain/test_identity.py` | `validate_user_id`: строка, пустая, пробелы, 128 и 129 символов, не-ASCII, не строка |
| `tests/adapters/test_jwt_verifier.py` | Все сценарии требования 9.2: действительный токен, истёкший, в пределах допуска, неверная подпись, неверные `iss` и `aud`, нет `sub`, `exp`, `iss`, `aud`, `alg=none`, HS256 с секретом из публичного ключа (токен собирается вручную через `hmac`, потому что PyJWT отказывается его создавать), `nbf` в будущем, `sub` пустой, не-ASCII, длиннее 128, `aud` списком; загрузка ключа: приватный, EC, мусор, пустой файл, отсутствующий файл |
| `tests/api/test_auth.py` | `401` для каждого случая с кодом, телом и `WWW-Authenticate`; в теле и в логе нет токена и причины отказа; `/health` и `/ready` без токена; `X-User-Id` игнорируется (с другим значением используется `sub`); запрос без токена и с некорректным телом получает `401`, а не `422`; при отказе use case не вызывается |
| `tests/test_issue_token.py` | Скрипт запускается как процесс (`subprocess`) во временном каталоге: в стандартном выводе только токен, токен проходит проверку тестовым публичным ключом, поля `sub`, `iss`, `aud`, `iat`, `exp` на месте, недопустимый `--sub`, `--ttl 0`, отсутствие ключа даёт код выхода 1 и подсказку |
| `tests/test_main.py` | Запуск падает с понятным сообщением при отсутствующем или неверном ключе, `lifespan` собирает верификатор |
| Обновление этапов 1 и 2 | Тесты, которые отправляли `X-User-Id`, переводятся на токены, коды успешных сценариев не меняются. Для сквозных тестов `get_token_verifier` подменяется реальным `JwtVerifier` на тестовом ключе |

Просроченный токен командой `make token` получить нельзя (`--ttl` должен быть положительным), поэтому сценарий «истёк» проверяется только автоматическими тестами, а не в Postman.

## Postman и документация
- В коллекции переменная `token` (его выписывает `make -s token`) и аутентификация Bearer на уровне коллекции вместо заголовка `X-User-Id`; переменная `userId` убирается.
- Новые запросы: без заголовка, схема `Basic`, мусорный токен, токен с изменённой подписью (все `401`).
- Steering: `tech.md` (PyJWT, `JWT_*`, команды `jwt-keys` и `token`), `structure.md` (новые файлы и правило про `domain/identity.py`), `observability.md` (`user_id` равен `sub`), `product.md` (аутентификация).

## Соответствие требованиям

| Требование | Где реализовано |
|---|---|
| 1. Аутентификация запросов | `api/dependencies.py`, `api/errors.py` |
| 2. Проверка токена | `adapters/jwt_verifier.py` |
| 3. Идентификатор пользователя | `domain/identity.py`, `JwtVerifier`, `get_user_id` |
| 4. Публичные эндпоинты | `routes/health.py` не зависит от `get_user_id` |
| 5. Формат ошибок | `api/errors.py`, `WWW-Authenticate` |
| 6. Конфигурация | `config.py` (`JwtSettings`), `load_public_key`, `main.py` |
| 7. Безопасность логов | отсутствие логирования токена, тесты на отсутствие токена в логе |
| 8. Выпуск токена | `scripts/issue_token.py`, `Makefile` |
| 9. Тестируемость и документация | тесты выше, Postman, steering |

## Решения, которые нужно подтвердить
1. **Порт `TokenVerifier` и объект `Principal`.** Это небольшая абстракция ради замены реализации (JWKS) и будущих ролей. Без неё `get_user_id` вызывал бы PyJWT напрямую, и правило слоёв нарушилось бы.
2. **Ловим `PyJWTError`, а не `InvalidTokenError`.** Это прямое следствие пробы: иначе атака HS256 с публичным ключом даст `500`.
3. **Принимаются только RSA-ключи.** EC-ключ при загрузке отклоняется, даже если он корректный публичный, потому что алгоритм у нас RS256.
4. **`JwtSettings` отдельно от `Settings`.** Иначе `make token` требовал бы ключи Langfuse и Ollama.
5. **Путь к ключу считается от каталога запуска.** Запуск из другого каталога сломает загрузку, и ошибка старта это покажет.
6. **Аутентификация выполняется до разбора тела.** Это нужно подтвердить тестом, потому что порядок разрешения зависимостей в FastAPI я здесь не проверял.
7. **`WWW-Authenticate: Bearer` без параметров** (как в требовании), без `error="invalid_token"` по RFC 6750.
8. **Допуск по часам и алгоритм не настраиваются** (константы), чтобы нельзя было ослабить проверку конфигурацией.
9. **Строка `sub` с ведущими или конечными пробелами**: правило `validate_user_id` сначала делает `strip()`; принимается ли такое значение как есть или нормализуется, нужно решить при реализации (я бы отклонял, чтобы `user_id` в токене и в трейсе совпадали).
