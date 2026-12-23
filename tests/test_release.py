"""Release consistency tests: an update only reaches users through a release."""

from __future__ import annotations

import json
import re
import tomllib
from importlib.metadata import version as installed_version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "custom_components" / "ha_linksys_routers" / "manifest.json"


def _manifest_version() -> str:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]


def test_manifest_and_project_versions_match() -> None:
    """The manifest, pyproject and README badge name the same version."""
    version = _manifest_version()
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == version
    assert f"version-{version}-informational" in (ROOT / "README.md").read_text(
        encoding="utf-8"
    )


def test_changelog_has_a_section_for_the_manifest_version() -> None:
    """The release workflow takes its notes from this section."""
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(
        rf"^## \[{re.escape(_manifest_version())}\] - \d{{4}}-\d{{2}}-\d{{2}}$",
        changelog,
        re.MULTILINE,
    )


def test_release_workflow_publishes_a_release_for_version_tags() -> None:
    """A version tag must end in a published GitHub release."""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(
        encoding="utf-8"
    )
    assert "tags:" in workflow
    assert "gh release create" in workflow
    assert "contents: write" in workflow


def test_test_plugin_matches_home_assistant() -> None:
    """The pinned test plugin is installed and equals the Home Assistant version."""
    plugin = installed_version("pytest-homeassistant")
    requirements = (ROOT / "requirements_test.txt").read_text(encoding="utf-8")
    assert f"pytest-homeassistant=={plugin}" in requirements.splitlines()
    assert installed_version("homeassistant") == plugin
