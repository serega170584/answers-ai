import logging

import pytest
from fastapi.testclient import TestClient

from answers_ai.api.dependencies import (
    get_answer_question,
    get_readiness_check,
    get_token_verifier,
)
from answers_ai.domain.models import Answer, Readiness
from answers_ai.main import app
from tests.jwt_support import (
    AUDIENCE,
    build_claims,
    build_token,
    forge_hs256,
    forge_unsigned,
)

QUESTION = {"question": "Сколько идёт доставка?"}
MARKER = "secret-marker"  # значение sub, которого не должно быть ни в ответах, ни в логах


class RecordingUseCase:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def execute(self, question: str, user_id: str) -> Answer:
        self.calls.append((question, user_id))
        return Answer(text="ok", trace_id="trace-1", context_found=False)


class FakeReadiness:
    async def check(self) -> Readiness:
        return Readiness(ready=True)


@pytest.fixture
def use_case():
    fake = RecordingUseCase()
    app.dependency_overrides[get_answer_question] = lambda: fake
    app.dependency_overrides[get_readiness_check] = lambda: FakeReadiness()
    yield fake
    app.dependency_overrides.pop(get_answer_question, None)
    app.dependency_overrides.pop(get_readiness_check, None)


@pytest.fixture
def client(use_case):
    return TestClient(app, raise_server_exceptions=False)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def post(client, headers=None, **kwargs):
    return client.post("/v1/answer", json=QUESTION, headers=headers, **kwargs)


def assert_unauthorized(response, code):
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert set(body["error"]) == {"code", "message"}


# --- успешная аутентификация -------------------------------------------------------------


def test_valid_token_is_accepted_and_user_comes_from_sub(client, use_case, make_headers):
    response = post(client, make_headers(sub="ivan"))

    assert response.status_code == 200
    assert use_case.calls == [(QUESTION["question"], "ivan")]


def test_scheme_name_is_case_insensitive(client, use_case, rsa_private_key):
    token = build_token(rsa_private_key)

    response = post(client, {"Authorization": f"bearer {token}"})

    assert response.status_code == 200


def test_sub_of_max_length_is_accepted(client, use_case, make_headers):
    assert post(client, make_headers(sub="u" * 128)).status_code == 200
    assert use_case.calls[0][1] == "u" * 128


def test_x_user_id_header_is_ignored_when_token_is_present(client, use_case, make_headers):
    response = post(client, {**make_headers(sub="ivan"), "X-User-Id": "other"})

    assert response.status_code == 200
    assert use_case.calls == [(QUESTION["question"], "ivan")]


# --- нет токена --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Token abc.def.ghi"},
        {"Authorization": "abc.def.ghi"},
    ],
    ids=[
        "no-header",
        "empty",
        "bearer-only",
        "bearer-space",
        "basic",
        "token-scheme",
        "bare-token",
    ],
)
def test_missing_or_non_bearer_authorization_returns_missing_token(client, use_case, headers):
    response = post(client, headers)

    assert_unauthorized(response, "missing_token")
    assert use_case.calls == []


def test_x_user_id_alone_does_not_authenticate(client, use_case):
    response = post(client, {"X-User-Id": "user-1"})

    assert_unauthorized(response, "missing_token")
    assert use_case.calls == []


# --- недействительный токен --------------------------------------------------------------


def invalid_token_cases(private_key, other_private_key, public_pem):
    return {
        "expired": (build_token(private_key, exp_in=-60), "token_expired"),
        "wrong-signature": (build_token(other_private_key), "invalid_token"),
        "wrong-issuer": (build_token(private_key, iss="evil"), "invalid_token"),
        "wrong-audience": (build_token(private_key, aud="other-service"), "invalid_token"),
        "not-yet-valid": (build_token(private_key, nbf_in=60), "invalid_token"),
        "missing-sub": (build_token(private_key, drop=("sub",)), "invalid_token"),
        "missing-exp": (build_token(private_key, drop=("exp",)), "invalid_token"),
        "missing-iss": (build_token(private_key, drop=("iss",)), "invalid_token"),
        "missing-aud": (build_token(private_key, drop=("aud",)), "invalid_token"),
        "alg-none": (forge_unsigned(build_claims()), "invalid_token"),
        "hs256-plain-secret": (
            forge_hs256(build_claims(), b"shared-secret-value"),
            "invalid_token",
        ),
        "hs256-public-key-as-secret": (forge_hs256(build_claims(), public_pem), "invalid_token"),
        "other-rsa-algorithm": (build_token(private_key, algorithm="RS512"), "invalid_token"),
        "garbage": ("not.a.jwt", "invalid_token"),
        "two-segments": ("aaa.bbb", "invalid_token"),
        "empty-sub": (build_token(private_key, sub=""), "invalid_token"),
        "padded-sub": (build_token(private_key, sub=" user"), "invalid_token"),
        "non-ascii-sub": (build_token(private_key, sub="usér"), "invalid_token"),
        "too-long-sub": (build_token(private_key, sub="u" * 129), "invalid_token"),
        "numeric-sub": (build_token(private_key, sub=123), "invalid_token"),
    }


# Имена сценариев нужны на этапе сбора тестов, когда ключей ещё нет. За тем, чтобы список
# совпадал с invalid_token_cases, следит test_case_names_match_cases.
CASE_NAMES = [
    "expired",
    "wrong-signature",
    "wrong-issuer",
    "wrong-audience",
    "not-yet-valid",
    "missing-sub",
    "missing-exp",
    "missing-iss",
    "missing-aud",
    "alg-none",
    "hs256-plain-secret",
    "hs256-public-key-as-secret",
    "other-rsa-algorithm",
    "garbage",
    "two-segments",
    "empty-sub",
    "padded-sub",
    "non-ascii-sub",
    "too-long-sub",
    "numeric-sub",
]


@pytest.fixture
def invalid_tokens(rsa_private_key, other_private_key, public_pem):
    return invalid_token_cases(rsa_private_key, other_private_key, public_pem)


def test_case_names_match_cases(invalid_tokens):
    assert sorted(CASE_NAMES) == sorted(invalid_tokens)


@pytest.mark.parametrize("name", CASE_NAMES)
def test_invalid_token_returns_401(client, use_case, invalid_tokens, name):
    token, code = invalid_tokens[name]

    response = post(client, bearer(token))

    assert_unauthorized(response, code)
    assert use_case.calls == []


@pytest.mark.parametrize("name", CASE_NAMES)
def test_401_body_does_not_reveal_token_or_reason(client, use_case, invalid_tokens, name):
    token, _ = invalid_tokens[name]

    text = post(client, bearer(token)).text

    assert token not in text
    for part in token.split("."):
        assert len(part) < 8 or part not in text
    for hint in (
        "Signature",
        "signature",
        "Issuer",
        "issuer",
        "Audience",
        AUDIENCE,
        "answers-ai-test",
        "InvalidSignatureError",
        "InvalidAlgorithmError",
        "reason",
    ):
        assert hint not in text


def test_invalid_token_is_logged_with_reason_but_without_token(
    client, use_case, make_headers, other_private_key, caplog
):
    token = build_token(other_private_key, sub=MARKER)

    with caplog.at_level(logging.DEBUG):
        response = post(client, bearer(token))

    assert response.status_code == 401
    assert "InvalidToken: InvalidSignatureError" in caplog.text
    assert token not in caplog.text
    assert token.split(".")[1] not in caplog.text
    assert MARKER not in caplog.text


def test_expired_token_is_logged_as_token_expired(client, use_case, rsa_private_key, caplog):
    token = build_token(rsa_private_key, exp_in=-60, sub=MARKER)

    with caplog.at_level(logging.DEBUG):
        post(client, bearer(token))

    assert "TokenExpired: ExpiredSignatureError" in caplog.text
    assert token not in caplog.text
    assert MARKER not in caplog.text


def test_missing_token_message_does_not_expose_internals(client, use_case):
    text = post(client).text

    for hint in ("RS256", "public", "key", "issuer", "answers-ai"):
        assert hint not in text


# --- аутентификация выполняется раньше остального ----------------------------------------


def test_missing_token_with_invalid_body_returns_401_not_422(client, use_case):
    response = client.post("/v1/answer", json={"question": ""})

    assert_unauthorized(response, "missing_token")


def test_malformed_json_is_rejected_before_authentication(client, use_case):
    # Ограничение FastAPI: нечитаемый JSON разбирается до зависимостей, поэтому ответ 422.
    # Поиск, модель и трейс при этом не запускаются, а в ответе нет ничего, кроме факта,
    # что тело не JSON.
    response = client.post(
        "/v1/answer", content="{not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"][0]["field"] == "body"
    assert use_case.calls == []


def test_invalid_token_with_invalid_body_returns_401_not_422(client, use_case, other_private_key):
    response = client.post(
        "/v1/answer", json={"question": ""}, headers=bearer(build_token(other_private_key))
    )

    assert_unauthorized(response, "invalid_token")


def test_valid_token_with_invalid_body_still_returns_422(client, use_case, auth_headers):
    response = client.post("/v1/answer", json={"question": ""}, headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# --- публичные эндпоинты -----------------------------------------------------------------


def test_health_is_available_without_token(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_is_available_without_token(client):
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_unknown_path_does_not_require_token(client):
    assert client.get("/no-such-path").status_code == 404


# --- сбои верификатора -------------------------------------------------------------------


def test_unexpected_verifier_failure_returns_500_without_details(client, use_case, auth_headers):
    class BrokenVerifier:
        def verify(self, token):
            raise RuntimeError("secret internal detail")

    app.dependency_overrides[get_token_verifier] = lambda: BrokenVerifier()

    response = post(client, auth_headers)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in response.text
    assert use_case.calls == []
