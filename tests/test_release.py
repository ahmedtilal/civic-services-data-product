import tomllib
from pathlib import Path

import civic_service_requests

ROOT = Path(__file__).parent.parent


def project_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def test_every_release_has_a_changelog_entry():
    # The release workflow publishes the entry as the release notes, so a bump without one fails here first.
    changelog = (ROOT / "CHANGELOG.md").read_text()

    assert f"\n## [{project_version()}] - " in changelog


def test_the_cli_reports_the_version_in_pyproject():
    assert civic_service_requests.__version__ == project_version()
