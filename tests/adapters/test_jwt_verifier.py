import jwt
import pytest

from answers_ai.adapters.jwt_verifier import JwtVerifier
from answers_ai.domain.errors import InvalidToken, TokenExpired
from answers_ai.domain.models import Principal
from tests.jwt_support import (
    AUDIENCE,
    ISSUER,
    build_claims,
    build_token,
    forge_hs256,
    forge_unsigned,
    raw_token,
)


@pytest.fixture
def verifier(public_key) -> JwtVerifier:
    return JwtVerifier(public_key, issuer=ISSUER, audience=AUDIENCE)


def assert_invalid(verifier, token, reason):
    with pytest.raises(InvalidToken) as exc_info:
        verifier.verify(token)
    assert exc_info.value.reason == reason
    return exc_info.value


# --- успешные случаи ---------------------------------------------------------------------


def test_valid_token_returns_principal(verifier, rsa_private_key):
    principal = verifier.verify(build_token(rsa_private_key))

    assert principal == Principal(user_id="user-1")


def test_user_id_is_taken_from_sub_unchanged(verifier, rsa_private_key):
    sub = "3f1c2a9e-7b4d-4c8e-9a10-2b5d6e7f8a90"

    assert verifier.verify(build_token(rsa_private_key, sub=sub)).user_id == sub


def test_sub_of_max_length_is_accepted(verifier, rsa_private_key):
    assert verifier.verify(build_token(rsa_private_key, sub="u" * 128)).user_id == "u" * 128


def test_audience_may_be_a_list_containing_expected_value(verifier, rsa_private_key):
    token = build_token(rsa_private_key, aud=["other", AUDIENCE])

    assert verifier.verify(token).user_id == "user-1"


def test_extra_claims_are_ignored(verifier, rsa_private_key):
    token = build_token(rsa_private_key, extra={"role": "admin", "email": "a@b.c"})

    assert verifier.verify(token) == Principal(user_id="user-1")


# --- срок действия и допуск по часам -----------------------------------------------------


def test_expired_token_raises_token_expired(verifier, rsa_private_key):
    with pytest.raises(TokenExpired) as exc_info:
        verifier.verify(build_token(rsa_private_key, exp_in=-60))

    assert exc_info.value.reason == "ExpiredSignatureError"


def test_token_expired_within_leeway_is_accepted(verifier, rsa_private_key):
    # допуск 10 секунд: токен, истёкший 5 секунд назад, ещё принимается
    assert verifier.verify(build_token(rsa_private_key, exp_in=-5)).user_id == "user-1"


def test_leeway_is_configurable_for_the_verifier(public_key, rsa_private_key):
    strict = JwtVerifier(public_key, issuer=ISSUER, audience=AUDIENCE, leeway=0)

    with pytest.raises(TokenExpired):
        strict.verify(build_token(rsa_private_key, exp_in=-5))


def test_token_not_yet_valid_is_rejected(verifier, rsa_private_key):
    token = build_token(rsa_private_key, nbf_in=60)

    assert_invalid(verifier, token, "ImmatureSignatureError")


def test_nbf_within_leeway_is_accepted(verifier, rsa_private_key):
    assert verifier.verify(build_token(rsa_private_key, nbf_in=5)).user_id == "user-1"


# --- подпись -----------------------------------------------------------------------------


def test_signature_by_another_key_is_rejected(verifier, other_private_key):
    assert_invalid(verifier, build_token(other_private_key), "InvalidSignatureError")


def test_tampered_payload_is_rejected(verifier, rsa_private_key):
    header, _, signature = build_token(rsa_private_key, sub="user-1").split(".")
    forged_payload = build_token(rsa_private_key, sub="admin").split(".")[1]

    token = f"{header}.{forged_payload}.{signature}"

    assert_invalid(verifier, token, "InvalidSignatureError")


def test_token_with_cut_signature_is_rejected(verifier, rsa_private_key):
    token = build_token(rsa_private_key)

    with pytest.raises(InvalidToken):
        verifier.verify(token[:-10])


# --- издатель, аудитория, обязательные поля ----------------------------------------------


def test_wrong_issuer_is_rejected(verifier, rsa_private_key):
    assert_invalid(verifier, build_token(rsa_private_key, iss="evil"), "InvalidIssuerError")


def test_wrong_audience_is_rejected(verifier, rsa_private_key):
    token = build_token(rsa_private_key, aud="other-service")

    assert_invalid(verifier, token, "InvalidAudienceError")


@pytest.mark.parametrize("claim", ["sub", "exp", "iss", "aud"])
def test_missing_required_claim_is_rejected(verifier, rsa_private_key, claim):
    token = build_token(rsa_private_key, drop=(claim,))

    assert_invalid(verifier, token, "MissingRequiredClaimError")


# --- алгоритмы ---------------------------------------------------------------------------


def test_alg_none_is_rejected(verifier):
    assert_invalid(verifier, forge_unsigned(build_claims()), "InvalidAlgorithmError")


def test_hs256_with_plain_secret_is_rejected(verifier):
    token = forge_hs256(build_claims(), b"a-shared-secret-of-sufficient-length")

    assert_invalid(verifier, token, "InvalidAlgorithmError")


def test_hs256_signed_with_public_key_as_secret_is_rejected(verifier, public_pem):
    # классическая атака подмены алгоритма: публичный ключ используется как секрет HMAC
    token = forge_hs256(build_claims(), public_pem)

    assert_invalid(verifier, token, "InvalidAlgorithmError")


def test_other_rsa_algorithm_is_rejected(verifier, rsa_private_key):
    token = build_token(rsa_private_key, algorithm="RS512")

    assert_invalid(verifier, token, "InvalidAlgorithmError")


# --- мусор на входе ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "token",
    [
        "",
        "   ",
        "not.a.jwt",
        "aaa.bbb",
        "a.b.c",
        "Bearer abc.def.ghi",
        "abc def",
        "тест",
        "x" * 10_000,
        "....",
        raw_token({"alg": "RS256"}, ["not", "an", "object"]),
        raw_token(["not", "an", "object"], {"sub": "a"}),
        raw_token({"alg": "RS256"}, "just a string"),
        raw_token({"alg": None}, {"sub": "a"}),
        raw_token({}, {"sub": "a"}),
    ],
    ids=lambda value: repr(value)[:40],
)
def test_garbage_is_rejected_as_invalid_token(verifier, token):
    with pytest.raises(InvalidToken):
        verifier.verify(token)


# --- идентификатор пользователя ----------------------------------------------------------


@pytest.mark.parametrize(
    "sub",
    ["", "   ", " user", "user ", "usér", "пользователь", "u" * 129, "a\nb"],
    ids=repr,
)
def test_invalid_sub_string_is_rejected(verifier, rsa_private_key, sub):
    assert_invalid(verifier, build_token(rsa_private_key, sub=sub), "invalid_subject")


@pytest.mark.parametrize("sub", [123, None, ["a"], {"id": 1}], ids=repr)
def test_non_string_sub_is_rejected(verifier, rsa_private_key, sub):
    token = build_token(rsa_private_key, sub=sub)

    with pytest.raises(InvalidToken):
        verifier.verify(token)


# --- устройство ошибок -------------------------------------------------------------------


def test_original_exception_is_kept_as_cause(verifier, other_private_key):
    error = assert_invalid(verifier, build_token(other_private_key), "InvalidSignatureError")

    assert isinstance(error.__cause__, jwt.InvalidSignatureError)


def test_error_text_does_not_contain_the_token(verifier, rsa_private_key, other_private_key):
    tokens = [
        build_token(other_private_key, sub="secret-marker"),
        build_token(rsa_private_key, iss="evil", sub="secret-marker"),
        build_token(rsa_private_key, exp_in=-60, sub="secret-marker"),
        build_token(rsa_private_key, sub="secret marker "),
    ]

    for token in tokens:
        with pytest.raises((InvalidToken, TokenExpired)) as exc_info:
            verifier.verify(token)
        text = str(exc_info.value)
        assert token not in text
        assert token.split(".")[1] not in text
        assert "secret-marker" not in text
