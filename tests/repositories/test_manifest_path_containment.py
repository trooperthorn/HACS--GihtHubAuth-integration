"""Regression tests for manifest-derived path containment (TOFIX.md S1).

Each test supplies a hostile value for the integration domain, filename or
persistent_directory and checks that HACS neither writes nor deletes anything
outside the directory it manages. A "victim" file next to the managed
directories stands in for the rest of the configuration directory.
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.hacs.base import HacsBase
from custom_components.hacs.exceptions import HacsException
from custom_components.hacs.repositories.base import HacsManifest
from custom_components.hacs.repositories.integration import HacsIntegrationRepository
from custom_components.hacs.utils.validate import Validate


def _victim(config_path: str) -> Path:
    """Create a directory with a file that must survive every test."""
    victim = Path(config_path, "victim")
    victim.mkdir(parents=True, exist_ok=True)
    (victim / "keep.txt").write_text("keep", encoding="utf-8")
    return victim


def _integration_manifest(domain: str) -> dict:
    return {
        "codeowners": ["@example"],
        "config_flow": False,
        "documentation": "https://example.invalid/docs",
        "domain": domain,
        "issue_tracker": "https://example.invalid/issues",
        "name": "Example",
        "version": "1.0.0",
    }


async def test_integration_uninstall_ignores_domain_outside_custom_components(
    repository_integration: HacsIntegrationRepository,
) -> None:
    config_path = repository_integration.hacs.core.config_path
    Path(config_path, "custom_components").mkdir(parents=True, exist_ok=True)
    victim = _victim(config_path)

    # A domain like this can be stored before validation existed, or arrive
    # by any path that skips the manifest check.
    repository_integration.data.domain = "../victim"
    repository_integration.content.path.local = repository_integration.localpath

    assert await repository_integration.remove_local_directory() is False
    assert (victim / "keep.txt").exists()


async def test_integration_validate_rejects_unsafe_manifest_domain(
    repository_integration: HacsIntegrationRepository,
) -> None:
    repository_integration.repository_manifest = HacsManifest.from_dict({"content_in_root": True})

    with (
        patch.object(repository_integration, "common_validate", AsyncMock()),
        patch.object(
            repository_integration,
            "async_get_integration_manifest",
            AsyncMock(return_value=_integration_manifest("../victim")),
        ),
    ):
        assert await repository_integration.validate_repository() is False

    assert repository_integration.data.domain == "test"
    assert repository_integration.content.path.local.endswith("/custom_components/test")
    assert any("domain" in error for error in repository_integration.validate.errors)


async def test_integration_refresh_keeps_domain_when_manifest_domain_is_unsafe(
    repository_integration: HacsIntegrationRepository,
) -> None:
    # A later release must not be able to move an installed integration's
    # directory by changing the domain in its manifest.
    repository_integration.repository_manifest = HacsManifest.from_dict({"content_in_root": True})

    with (
        patch.object(repository_integration, "common_update", AsyncMock(return_value=True)),
        patch.object(
            repository_integration,
            "async_get_integration_manifest",
            AsyncMock(return_value=_integration_manifest("..")),
        ),
    ):
        # The repository fixture replaces update_repository with a no-op, so
        # call the real implementation directly.
        await HacsIntegrationRepository.update_repository(
            repository_integration, ignore_issues=True, force=True
        )

    assert repository_integration.data.domain == "test"
    assert repository_integration.content.path.local.endswith("/custom_components/test")


async def test_install_refuses_persistent_directory_outside_integration(
    repository_integration: HacsIntegrationRepository,
) -> None:
    config_path = repository_integration.hacs.core.config_path
    Path(repository_integration.localpath).mkdir(parents=True, exist_ok=True)
    victim = _victim(config_path)

    repository_integration.content.path.local = repository_integration.localpath
    repository_integration.repository_manifest = HacsManifest.from_dict(
        {"persistent_directory": "../../victim"}
    )

    # The download fails, which is when the persistent directory backup would
    # never be restored.
    with (
        patch.object(
            repository_integration,
            "download_content",
            AsyncMock(side_effect=HacsException("download failed")),
        ),
        pytest.raises(HacsException),
    ):
        await repository_integration.async_install_repository(version="3")

    assert (victim / "keep.txt").exists()


async def test_release_zip_filename_cannot_leave_temporary_directory(
    hacs: HacsBase,
    repository_integration: HacsIntegrationRepository,
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    temp_dir = work / "tmp-download"
    temp_dir.mkdir(parents=True)
    repository_integration.repository_manifest = HacsManifest.from_dict(
        {"filename": "../escaped.zip", "zip_release": True}
    )
    validate = Validate()

    with (
        patch.object(hacs, "async_download_file", AsyncMock(return_value=b"not a zip file")),
        patch(
            "custom_components.hacs.repositories.base.tempfile.mkdtemp",
            return_value=str(temp_dir),
        ),
    ):
        await repository_integration.async_download_zip_file(
            {"name": "escaped.zip", "url": "https://example.invalid/escaped.zip"}, validate
        )

    assert not (work / "escaped.zip").exists()
    assert validate.errors


async def test_repository_zip_filename_cannot_leave_temporary_directory(
    hacs: HacsBase,
    repository_integration: HacsIntegrationRepository,
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    temp_dir = work / "tmp-download"
    temp_dir.mkdir(parents=True)
    repository_integration.repository_manifest = HacsManifest.from_dict(
        {"filename": "../escaped.zip"}
    )

    with (
        patch.object(hacs, "async_download_file", AsyncMock(return_value=b"not a zip file")),
        patch(
            "custom_components.hacs.repositories.base.tempfile.mkdtemp",
            return_value=str(temp_dir),
        ),
        # Before containment the bytes were written and then failed to open as
        # a zip; after it the path is refused. Either way the call fails, and
        # the assertion below is what matters.
        pytest.raises(Exception),  # noqa: B017
    ):
        await repository_integration.download_repository_zip()

    assert not (work / "escaped.zip").exists()


async def test_template_uninstall_ignores_filename_outside_custom_templates(
    repository_template,
) -> None:
    config_path = repository_template.hacs.core.config_path
    Path(config_path, "custom_templates").mkdir(parents=True, exist_ok=True)
    victim = Path(config_path, "victim.yaml")
    victim.write_text("keep", encoding="utf-8")

    # update_repository copies hacs.json filename into file_name without the
    # checks validate_repository applies, so uninstall must not trust it.
    repository_template.data.file_name = "../victim.yaml"
    repository_template.content.path.local = repository_template.localpath

    assert await repository_template.remove_local_directory() is False
    assert victim.exists()


async def test_restore_drops_stored_domain_outside_custom_components(
    hacs: HacsBase,
    repository_integration: HacsIntegrationRepository,
) -> None:
    hacs.repositories.register(repository_integration)

    hacs.data.async_restore_repository(
        str(repository_integration.data.id),
        {
            "full_name": repository_integration.data.full_name,
            "domain": "../victim",
            "installed": True,
        },
    )

    assert repository_integration.data.domain is None
    assert "victim" not in repository_integration.content.path.local
