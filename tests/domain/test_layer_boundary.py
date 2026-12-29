import ast
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[2] / "src" / "answers_ai" / "domain"
FORBIDDEN = {"fastapi", "openai", "langfuse", "pydantic", "starlette", "httpx"}


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_domain_does_not_import_infrastructure_libraries():
    files = sorted(DOMAIN_DIR.glob("*.py"))
    assert files, "domain-модули не найдены"

    for path in files:
        violations = _imported_roots(path) & FORBIDDEN
        assert not violations, f"{path.name} импортирует {sorted(violations)}"
