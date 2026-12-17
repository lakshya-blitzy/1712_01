#!/usr/bin/env python3
"""Presence-and-format check for the configuration variable names.

Reads ``config/required_env.json``, which owns the inventory of variable names,
purposes, expected formats and optionality, and reports one verdict line per
entry in manifest order::

    NAME: present
    NAME: absent
    NAME: malformed

``present`` means the name is set and its value satisfies the format its own
manifest entry names, ``absent`` means the name is not set at all, and
``malformed`` means the name is set but fails that format. No value, length,
character window, digest, encoding or reversal of a value is ever produced, so
the report can be shared without disclosing one. Value-level drift ("has a
secret changed since its last run?") is deliberately not answered, because
evidencing it would require persisting a value-derived form of the secret; its
durable substitute is the secrets manager's own rotation metadata.

Exit codes:
    0  every non-optional entry is ``present``
    1  drift: at least one non-optional entry is ``absent`` or ``malformed``
    2  the check could not run: the manifest is missing, unreadable, not valid
       JSON, or does not match its schema
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

MANIFEST_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "required_env.json"
)

PRESENT = "present"
ABSENT = "absent"
MALFORMED = "malformed"

_ABSENT = object()


def _is_non_empty(value: str) -> bool:
    """A non-empty string whose first and last characters are not whitespace.

    ``str.strip`` removes exactly the leading and trailing characters
    ``str.isspace`` reports, so comparing the stripped value with the original
    decides the same question without indexing into the value: no character
    position of a configuration value is ever written here.
    """
    return value != "" and value.strip() == value


def _is_hostname(value: str) -> bool:
    """A non-empty string containing no whitespace and no ``://``."""
    if value == "" or "://" in value:
        return False
    return not any(ch.isspace() for ch in value)


def _is_port(value: str) -> bool:
    """Digits only, forming an integer from 1 to 65535.

    Digits are restricted to ASCII, because Unicode digits such as ``\u00b2``
    and ``\u0661`` satisfy ``str.isdigit`` while ``int`` rejects some of
    them.
    """
    if not (value.isascii() and value.isdigit()):
        return False
    return 1 <= int(value) <= 65535


PREDICATES: dict[str, Callable[[str], bool]] = {
    "non_empty": _is_non_empty,
    "hostname": _is_hostname,
    "port": _is_port,
}


class ManifestError(Exception):
    """The manifest could not be read, parsed or recognised as its schema."""


def load_manifest(path: Path) -> list[dict[str, Any]]:
    """Return the manifest's validated entries, or raise a manifest error.

    Error messages name the path, the entry and the offending key, and never
    carry a configuration value.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        raise ManifestError(f"cannot read manifest: {reason}") from None
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(
            "manifest is not valid JSON at line "
            f"{exc.lineno}, column {exc.colno}"
        ) from None

    if not isinstance(document, dict):
        raise ManifestError("manifest must be a JSON object")
    declared_formats = document.get("formats")
    if not isinstance(declared_formats, dict):
        raise ManifestError("manifest key 'formats' must be an object")
    entries = document.get("variables")
    if not isinstance(entries, list):
        raise ManifestError("manifest key 'variables' must be an array")

    seen: set[str] = set()
    for index, entry in enumerate(entries):
        location = f"variables[{index}]"
        if not isinstance(entry, dict):
            raise ManifestError(f"{location} must be an object")
        name = entry.get("name")
        if not isinstance(name, str) or name == "":
            raise ManifestError(f"{location} has no valid 'name'")
        if name in seen:
            raise ManifestError(f"{location} repeats the name {name}")
        seen.add(name)
        for key in ("purpose", "format"):
            if not isinstance(entry.get(key), str) or entry[key] == "":
                raise ManifestError(
                    f"{location} ({name}) has no valid '{key}'"
                )
        for key in ("secret", "optional"):
            if not isinstance(entry.get(key), bool):
                raise ManifestError(
                    f"{location} ({name}) has no boolean '{key}'"
                )
        if entry["format"] not in declared_formats:
            reason = f"names a format absent from 'formats': {entry['format']}"
            raise ManifestError(f"{location} ({name}) {reason}")
        if entry["format"] not in PREDICATES:
            reason = f"names an unsupported format: {entry['format']}"
            raise ManifestError(f"{location} ({name}) {reason}")
    return entries


def verdict(entry: dict[str, Any]) -> str:
    """Return ``present``, ``absent`` or ``malformed`` for one manifest entry.

    Presence is decided on whether the name is set at all, so a variable set to
    the empty string is ``malformed`` rather than ``absent``.
    """
    value = os.environ.get(entry["name"], _ABSENT)
    if value is _ABSENT:
        return ABSENT
    return PRESENT if PREDICATES[entry["format"]](value) else MALFORMED


def main() -> int:
    """Print one verdict line per manifest entry and return the exit code."""
    try:
        entries = load_manifest(MANIFEST_PATH)
    except ManifestError as exc:
        print(f"check_config: {MANIFEST_PATH}: {exc}", file=sys.stderr)
        return 2

    drifted = False
    for entry in entries:
        result = verdict(entry)
        print(f"{entry['name']}: {result}")
        if result != PRESENT and not entry["optional"]:
            drifted = True
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.exit(main())
