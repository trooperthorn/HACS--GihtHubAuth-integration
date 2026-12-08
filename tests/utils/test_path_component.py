"""Tests for the path containment helpers in utils/path.py.

A repository describes itself through manifest.json (the integration domain)
and hacs.json (filename and persistent_directory). HACS joins those values
onto directories it manages, so each one must be a single path component and
the joined path must stay under its root. See TOFIX.md S1.
"""

import pytest

from custom_components.hacs.exceptions import HacsException
from custom_components.hacs.utils.path import contained_path, is_safe_path_component

from tests.utils.test_validate_path_fields import SAFE_COMPONENTS, UNSAFE_COMPONENTS


@pytest.mark.parametrize("value", UNSAFE_COMPONENTS)
def test_is_safe_path_component_rejects_unsafe_values(value: str) -> None:
    assert not is_safe_path_component(value)


@pytest.mark.parametrize("value", [None, 1, ["example"]])
def test_is_safe_path_component_rejects_non_strings(value: object) -> None:
    assert not is_safe_path_component(value)


@pytest.mark.parametrize("value", SAFE_COMPONENTS)
def test_is_safe_path_component_accepts_plain_names(value: str) -> None:
    assert is_safe_path_component(value)


@pytest.mark.parametrize("value", UNSAFE_COMPONENTS)
def test_contained_path_refuses_unsafe_values(tmp_path, value: str) -> None:
    with pytest.raises(HacsException):
        contained_path(str(tmp_path), value)


@pytest.mark.parametrize("value", SAFE_COMPONENTS)
def test_contained_path_joins_plain_names(tmp_path, value: str) -> None:
    # The joined string keeps the same "<root>/<name>" shape the callers built
    # before, so stored paths and diagnostics output do not change.
    assert contained_path(str(tmp_path), value) == f"{tmp_path}/{value}"
