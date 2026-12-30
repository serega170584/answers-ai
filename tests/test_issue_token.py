import os
import shutil
import subprocess
import sys
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from answers_ai.adapters.jwt_verifier import JwtVerifier
from tests.jwt_support import AUDIENCE, ISSUER

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_ROOT / "scripts" / "issue_token.py"


@pytest.fixture
def workdir(tmp_path, private_pem):
    """Рабочий каталог с приватным ключом по пути по умолчанию (.keys/jwt_private.pem)."""
    keys = tmp_path / ".keys"
    keys.mkdir()
    (keys / "jwt_private.pem").write_bytes(private_pem)
    return tmp_path


def run(cwd, *args, env=None, drop_env=()):
    """Запускает скрипт отдельным процессом, как это делает `make token`."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith("JWT_")}
    environment.update({"JWT_ISSUER": ISSUER, "JWT_AUDIENCE": AUDIENCE})
    environment.update(env or {})
    for name in drop_env:
        environment.pop(name, None)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


def decode(token, public_key, **kwargs):
    return jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
        audience=kwargs.get("audience", AUDIENCE),
        issuer=kwargs.get("issuer", ISSUER),
    )


# --- успешный выпуск ---------------------------------------------------------------------


def test_prints_only_the_token(workdir):
    result = run(workdir)

    assert result.returncode == 0
    assert result.stderr == ""
    lines = result.stdout.split("\n")
    assert len(lines) == 2 and lines[1] == ""  # одна строка и перевод строки
    assert lines[0].count(".") == 2 and " " not in lines[0]


def test_default_claims(workdir, public_key):
    token = run(workdir).stdout.strip()

    claims = decode(token, public_key)

    assert claims["sub"] == "dev-user"
    assert claims["iss"] == ISSUER
    assert claims["aud"] == AUDIENCE
    assert claims["exp"] - claims["iat"] == 3600
    assert set(claims) == {"sub", "iss", "aud", "iat", "exp"}


def test_custom_sub_and_ttl(workdir, public_key):
    token = run(workdir, "--sub", "ivan", "--ttl", "600").stdout.strip()

    claims = decode(token, public_key)

    assert claims["sub"] == "ivan"
    assert claims["exp"] - claims["iat"] == 600


def test_token_is_accepted_by_service_verifier(workdir, public_key):
    token = run(workdir, "--sub", "ivan").stdout.strip()

    principal = JwtVerifier(public_key, issuer=ISSUER, audience=AUDIENCE).verify(token)

    assert principal.user_id == "ivan"


def test_token_header_uses_rs256(workdir):
    token = run(workdir).stdout.strip()

    assert jwt.get_unverified_header(token)["alg"] == "RS256"


def test_key_path_can_be_given_explicitly(tmp_path, private_pem, public_key):
    key_file = tmp_path / "elsewhere.pem"
    key_file.write_bytes(private_pem)

    result = run(tmp_path, "--key", str(key_file))

    assert result.returncode == 0
    assert decode(result.stdout.strip(), public_key)["sub"] == "dev-user"


# --- issuer и audience из настроек сервиса -----------------------------------------------


def test_issuer_and_audience_come_from_environment(workdir, public_key):
    result = run(workdir, env={"JWT_ISSUER": "custom-iss", "JWT_AUDIENCE": "custom-aud"})

    claims = decode(result.stdout.strip(), public_key, issuer="custom-iss", audience="custom-aud")

    assert claims["iss"] == "custom-iss"
    assert claims["aud"] == "custom-aud"


def test_issuer_and_audience_come_from_dotenv_file(workdir, public_key):
    (workdir / ".env").write_text("JWT_ISSUER=from-dotenv\nJWT_AUDIENCE=aud-dotenv\n")

    result = run(workdir, drop_env=("JWT_ISSUER", "JWT_AUDIENCE"))

    claims = decode(result.stdout.strip(), public_key, issuer="from-dotenv", audience="aud-dotenv")
    assert claims["iss"] == "from-dotenv"


def test_defaults_match_service_defaults(workdir, public_key):
    result = run(workdir, drop_env=("JWT_ISSUER", "JWT_AUDIENCE"))

    claims = decode(
        result.stdout.strip(), public_key, issuer="answers-ai-dev", audience="answers-ai"
    )
    assert claims["sub"] == "dev-user"


def test_works_without_langfuse_and_ollama_settings(workdir):
    environment_names = ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "MODEL")

    result = run(workdir, drop_env=environment_names)

    assert result.returncode == 0


# --- отказы ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sub",
    ["", "   ", " user", "user ", "usér", "пользователь", "u" * 129, "a\nb"],
    ids=repr,
)
def test_invalid_sub_is_rejected_without_issuing_a_token(workdir, sub):
    result = run(workdir, "--sub", sub)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "--sub" in result.stderr


@pytest.mark.parametrize("ttl", ["0", "-5"])
def test_non_positive_ttl_is_rejected(workdir, ttl):
    result = run(workdir, "--ttl", ttl)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "--ttl" in result.stderr


def test_non_numeric_ttl_is_rejected(workdir):
    result = run(workdir, "--ttl", "abc")

    assert result.returncode != 0
    assert result.stdout == ""


def test_missing_private_key_suggests_how_to_create_it(tmp_path):
    result = run(tmp_path)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "make jwt-keys" in result.stderr


def test_public_key_instead_of_private_is_rejected(tmp_path, public_pem):
    key_file = tmp_path / "public.pem"
    key_file.write_bytes(public_pem)

    result = run(tmp_path, "--key", str(key_file))

    assert result.returncode == 1
    assert result.stdout == ""
    assert "приватный ключ" in result.stderr
    assert public_pem.decode().splitlines()[1] not in result.stderr


def test_garbage_key_is_rejected_without_echoing_its_content(tmp_path):
    key_file = tmp_path / "garbage.pem"
    key_file.write_text("VERY-SECRET-CONTENT-MARKER")

    result = run(tmp_path, "--key", str(key_file))

    assert result.returncode == 1
    assert result.stdout == ""
    assert "VERY-SECRET-CONTENT-MARKER" not in result.stderr


def test_non_rsa_private_key_is_rejected(tmp_path):
    ec_private = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    key_file = tmp_path / "ec.pem"
    key_file.write_bytes(ec_private)

    result = run(tmp_path, "--key", str(key_file))

    assert result.returncode == 1
    assert result.stdout == ""
    assert "RSA" in result.stderr


# --- побочные эффекты --------------------------------------------------------------------


def test_token_is_not_written_to_files(workdir):
    before = sorted(str(p.relative_to(workdir)) for p in workdir.rglob("*"))

    result = run(workdir, "--sub", "ivan")
    token = result.stdout.strip()

    after = sorted(str(p.relative_to(workdir)) for p in workdir.rglob("*"))
    assert before == after
    for path in workdir.rglob("*"):
        if path.is_file():
            assert token not in path.read_text(errors="ignore")


# --- цель Makefile -----------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("make") is None, reason="make не установлен")
def test_make_target_passes_parameters_to_the_script():
    result = subprocess.run(
        ["make", "-n", "token", "SUB=ivan", "TTL=60"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0
    assert 'scripts/issue_token.py --sub "ivan" --ttl "60"' in result.stdout


@pytest.mark.skipif(shutil.which("make") is None, reason="make не установлен")
def test_make_target_has_defaults():
    result = subprocess.run(
        ["make", "-n", "token"], cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60
    )

    assert 'scripts/issue_token.py --sub "dev-user" --ttl "3600"' in result.stdout
