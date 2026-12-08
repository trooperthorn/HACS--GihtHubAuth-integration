"""Schema tests for manifest-derived path fields.

filename and persistent_directory in hacs.json, and the integration domain in
manifest.json and in the data server's integration data, are joined into
filesystem paths, so the schemas must only accept a single path component.
See TOFIX.md S1.
"""

import pytest
from voluptuous.error import Invalid

from custom_components.hacs.utils.validate import (
    HACS_MANIFEST_JSON_SCHEMA,
    INTEGRATION_MANIFEST_JSON_SCHEMA,
    VALIDATE_FETCHED_V2_REPO_DATA,
)

# Values that would let a joined path leave its root, or that are not a path
# component at all. Absolute paths and separators are covered for both POSIX
# and Windows spellings.
UNSAFE_COMPONENTS = (
    "",
    ".",
    "..",
    "../outside",
    "..\\outside",
    "nested/name",
    "nested\\name",
    "/absolute",
    "/etc/passwd",
    "C:\\absolute",
    "name\x00suffix",
)

SAFE_COMPONENTS = ("example", "my_integration", "card.js", "release.zip", "userfiles", "..data")


@pytest.mark.parametrize("key", ["filename", "persistent_directory"])
@pytest.mark.parametrize("value", UNSAFE_COMPONENTS)
def test_hacs_json_schema_rejects_unsafe_path_fields(key: str, value: str) -> None:
    with pytest.raises(Invalid):
        HACS_MANIFEST_JSON_SCHEMA({"name": "My awesome thing", key: value})


@pytest.mark.parametrize("key", ["filename", "persistent_directory"])
@pytest.mark.parametrize("value", SAFE_COMPONENTS)
def test_hacs_json_schema_accepts_plain_path_fields(key: str, value: str) -> None:
    assert HACS_MANIFEST_JSON_SCHEMA({"name": "My awesome thing", key: value})[key] == value


BASE_INTEGRATION_MANIFEST = {
    "codeowners": ["test"],
    "documentation": "https://hacs.xyz/",
    "domain": "myawesomething",
    "issue_tracker": "https://hacs.xyz/",
    "name": "My awesome thing",
    "version": "1.2",
}


@pytest.mark.parametrize("value", UNSAFE_COMPONENTS)
def test_integration_manifest_schema_rejects_unsafe_domain(value: str) -> None:
    with pytest.raises(Invalid):
        INTEGRATION_MANIFEST_JSON_SCHEMA({**BASE_INTEGRATION_MANIFEST, "domain": value})


def test_integration_manifest_schema_accepts_plain_domain() -> None:
    assert INTEGRATION_MANIFEST_JSON_SCHEMA(BASE_INTEGRATION_MANIFEST)["domain"] == "myawesomething"


BASE_V2_INTEGRATION_DATA = {
    "description": "Example",
    "domain": "example",
    "etag_repository": "123",
    "full_name": "example/example",
    "last_commit": "abc123",
    "last_fetched": 0,
    "last_updated": "2026-01-01T00:00:00Z",
    "manifest": {"name": "Example"},
    "manifest_name": "Example",
}


@pytest.mark.parametrize("value", UNSAFE_COMPONENTS)
def test_v2_integration_data_rejects_unsafe_domain(value: str) -> None:
    # data_client drops any entry that fails this validator, so a domain from
    # the data server can never reach path building.
    with pytest.raises(Invalid):
        VALIDATE_FETCHED_V2_REPO_DATA["integration"]({**BASE_V2_INTEGRATION_DATA, "domain": value})


def test_v2_integration_data_accepts_plain_domain() -> None:
    validated = VALIDATE_FETCHED_V2_REPO_DATA["integration"](BASE_V2_INTEGRATION_DATA)
    assert validated["domain"] == "example"
