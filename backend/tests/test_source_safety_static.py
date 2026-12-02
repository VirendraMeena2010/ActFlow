"""Source-only safety checks. No dotenv contents, database, or credential values."""

import ast
import re
from pathlib import Path

from app.core.config import Settings


def test_backend_source_has_no_embedded_provider_keys_or_private_key_blocks():
    root = Path(__file__).resolve().parents[1] / "app"
    suspicious = re.compile(
        r"sk-(?:proj-)?[A-Za-z0-9_-]{24,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"
    )
    findings = []
    for path in root.rglob("*.py"):
        if path.name.lower().startswith(".env"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and suspicious.search(node.value)
            ):
                findings.append(f"{path.relative_to(root)}:{node.lineno}")
    assert not findings, "Credential-shaped source literals at: " + ", ".join(findings)


def test_provider_credentials_are_optional_without_literal_defaults_and_repr_hidden():
    for name in (
        "llm_openai_api_key",
        "google_client_id",
        "google_client_secret",
        "integration_encryption_key",
    ):
        field = Settings.model_fields[name]
        assert field.default is None
        assert field.repr is False
    assert Settings.model_fields["jwt_secret_key"].is_required()
    assert Settings.model_fields["jwt_secret_key"].repr is False


def test_all_migration_revision_modules_have_no_top_level_execution_calls():
    versions = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    for path in versions.glob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        assert not any(
            isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) for node in tree.body
        ), path.name
