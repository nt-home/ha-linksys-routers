"""Layer rules: dependencies point inward only."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "ha_linksys_routers"
PACKAGE = "custom_components.ha_linksys_routers"


def _imports(path: Path) -> set[str]:
    """Return absolute module names imported by a file (relative ones resolved)."""
    tree = ast.parse(path.read_text())
    package = ".".join([PACKAGE, *path.relative_to(ROOT).parent.parts]).rstrip(".")
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - (node.level - 1)]
                module = ".".join([*base, *([node.module] if node.module else [])])
                found.add(module)
                found.update(f"{module}.{alias.name}" for alias in node.names)
            elif node.module:
                found.add(node.module)
    return found


def _files(layer: str) -> list[Path]:
    # Skip macOS AppleDouble files (``._name.py``) left on external drives.
    return sorted(p for p in (ROOT / layer).glob("*.py") if not p.name.startswith("."))


@pytest.mark.parametrize("layer", ["domain", "infrastructure"])
def test_inner_layers_never_import_home_assistant(layer: str) -> None:
    """Domain and infrastructure stay free of Home Assistant."""
    for path in _files(layer):
        bad = [m for m in _imports(path) if m.split(".")[0] == "homeassistant"]
        assert not bad, f"{path.name} imports {bad}"


def test_domain_imports_nothing_from_other_layers() -> None:
    """The domain depends on no other layer."""
    for path in _files("domain"):
        bad = [
            m
            for m in _imports(path)
            if m.startswith(PACKAGE) and not m.startswith(f"{PACKAGE}.domain")
        ]
        assert not bad, f"{path.name} imports {bad}"


def test_infrastructure_never_imports_application_or_presentation() -> None:
    """Infrastructure depends only on the domain."""
    allowed = (f"{PACKAGE}.domain", f"{PACKAGE}.infrastructure")
    for path in _files("infrastructure"):
        bad = [
            m
            for m in _imports(path)
            if m.startswith(PACKAGE) and not m.startswith(allowed)
        ]
        assert not bad, f"{path.name} imports {bad}"


def test_application_never_imports_presentation_or_infrastructure_adapters() -> None:
    """Only the factory of the application layer reaches the adapters."""
    presentation = {
        f"{PACKAGE}.{p.stem}"
        for p in ROOT.glob("*.py")
        if not p.name.startswith(".") and p.stem not in {"const", "__init__"}
    }
    for path in _files("application"):
        for module in _imports(path):
            assert module not in presentation, f"{path.name} imports {module}"
            if path.name != "factory.py":  # the composition root builds adapters
                assert not module.startswith(f"{PACKAGE}.infrastructure.transport")
                assert not module.startswith(f"{PACKAGE}.infrastructure.linksys_client")
