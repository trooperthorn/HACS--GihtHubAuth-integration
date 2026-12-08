"""Path utils"""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from typing import TYPE_CHECKING

from ..exceptions import HacsException

if TYPE_CHECKING:
    from ..base import HacsBase


@lru_cache(maxsize=1)
def _get_safe_paths(
    config_path: str,
    appdaemon_path: str,
    plugin_path: str,
    python_script_path: str,
    theme_path: str,
) -> set[str]:
    """Get safe paths."""
    return {
        Path(f"{config_path}/{appdaemon_path}").as_posix(),
        Path(f"{config_path}/{plugin_path}").as_posix(),
        Path(f"{config_path}/{python_script_path}").as_posix(),
        Path(f"{config_path}/{theme_path}").as_posix(),
        Path(f"{config_path}/custom_components/").as_posix(),
        Path(f"{config_path}/custom_templates/").as_posix(),
    }


def is_safe(hacs: HacsBase, path: str | Path) -> bool:
    """Helper to check if path is safe to remove."""
    configuration = hacs.configuration
    return Path(path).as_posix() not in _get_safe_paths(
        hacs.core.config_path,
        configuration.appdaemon_path,
        configuration.plugin_path,
        configuration.python_script_path,
        configuration.theme_path,
    )


# Values that name the current or parent directory instead of an entry in it.
_RELATIVE_DIRECTORY_NAMES = frozenset({"", ".", ".."})

# Both separators are refused on every platform so a manifest cannot rely on
# how the host interprets them. A leading separator is how absolute paths are
# spelled, so this also refuses absolute values. NUL is refused because the
# operating system would truncate the path at it.
_FORBIDDEN_COMPONENT_CHARACTERS = ("/", "\\", "\x00")


def is_safe_path_component(value: object) -> bool:
    """Return True if value can be used as exactly one path component.

    HACS joins a few values that a repository supplies about itself onto
    directories it manages: the integration domain from manifest.json, and
    filename and persistent_directory from hacs.json. A value that is empty,
    is "." or "..", is absolute, or contains a separator could point the
    joined path somewhere else, so it is not a safe component.
    """
    return (
        isinstance(value, str)
        and value not in _RELATIVE_DIRECTORY_NAMES
        and not any(character in value for character in _FORBIDDEN_COMPONENT_CHARACTERS)
    )


def contained_path(root: str, component: str) -> str:
    """Return root joined with component, refusing anything that leaves root.

    The component must pass is_safe_path_component, and the joined path is
    normalised and must sit strictly inside root. The second check is defence
    in depth, so a future caller that relaxes the component rules still
    cannot escape root.

    Normalisation is lexical (os.path.normpath) rather than Path.resolve on
    purpose. Nothing HACS downloads can create a symbolic link (zipfile writes
    link entries as plain files), and following links would refuse legitimate
    setups where a managed directory is a link to another disk.

    The result keeps the "<root>/<component>" form the callers built before,
    so stored paths and diagnostics output do not change.

    Raises HacsException when the component is unsafe or escapes root.
    """
    if not is_safe_path_component(component):
        raise HacsException(f"'{component}' is not a single path component")
    normalised_root = Path(os.path.normpath(root))
    candidate = Path(os.path.normpath(normalised_root / component))
    if normalised_root not in candidate.parents:
        raise HacsException(f"'{component}' resolves outside '{root}'")
    return f"{root}/{component}"
