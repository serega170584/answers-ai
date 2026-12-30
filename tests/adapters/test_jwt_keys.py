import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from answers_ai.adapters.jwt_verifier import JwtKeyError, JwtVerifier, load_public_key
from tests.jwt_support import AUDIENCE, ISSUER, build_token


def write(tmp_path, data: bytes, name="key.pem"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_loads_public_rsa_key(tmp_path, public_pem):
    key = load_public_key(write(tmp_path, public_pem))

    assert isinstance(key, RSAPublicKey)


def test_accepts_path_as_string(tmp_path, public_pem):
    assert isinstance(load_public_key(str(write(tmp_path, public_pem))), RSAPublicKey)


def test_loaded_key_verifies_tokens(tmp_path, public_pem, rsa_private_key):
    key = load_public_key(write(tmp_path, public_pem))
    verifier = JwtVerifier(key, issuer=ISSUER, audience=AUDIENCE)

    assert verifier.verify(build_token(rsa_private_key)).user_id == "user-1"


def test_private_key_is_rejected(tmp_path, private_pem):
    path = write(tmp_path, private_pem)

    with pytest.raises(JwtKeyError) as exc_info:
        load_public_key(path)

    message = str(exc_info.value)
    assert "публичный ключ" in message
    # содержимое файла в сообщение не попадает
    assert private_pem.decode().splitlines()[1] not in message
    assert "BEGIN" not in message


def test_ec_public_key_is_rejected(tmp_path):
    ec_public = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )

    with pytest.raises(JwtKeyError, match="RSA"):
        load_public_key(write(tmp_path, ec_public))


@pytest.mark.parametrize(
    "content",
    [
        b"not a pem file",
        b"",
        b"-----BEGIN PUBLIC KEY-----\nbm90IGEga2V5\n-----END PUBLIC KEY-----\n",
    ],
    ids=["garbage", "empty", "broken-pem"],
)
def test_invalid_file_content_is_rejected(tmp_path, content):
    with pytest.raises(JwtKeyError, match="публичный ключ"):
        load_public_key(write(tmp_path, content))


def test_missing_file_suggests_how_to_create_keys(tmp_path):
    with pytest.raises(JwtKeyError, match="make jwt-keys"):
        load_public_key(tmp_path / "missing.pem")


def test_unreadable_path_is_reported_as_key_error(tmp_path):
    with pytest.raises(JwtKeyError, match="Не удалось прочитать"):
        load_public_key(tmp_path)  # каталог вместо файла


def test_error_messages_are_free_of_file_contents(tmp_path):
    secret = b"VERY-SECRET-CONTENT-MARKER"

    with pytest.raises(JwtKeyError) as exc_info:
        load_public_key(write(tmp_path, secret))

    assert secret.decode() not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
