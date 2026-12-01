"""Unit tests for profile name validation and path traversal protection."""

from __future__ import annotations

from pathlib import Path

import pytest

from ap.utils.validation import ValidationError, ensure_within_directory, validate_profile_name


@pytest.mark.parametrize(
    "name",
    ["p1", "work-acct", "personal_1", "Client A", "a" * 64],
)
def test_valid_profile_names(name: str) -> None:
    assert validate_profile_name(name) == name.strip()


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        "../escape",
        "foo/bar",
        r"foo\bar",
        ".hidden",
        "a" * 65,
        "bad@name",
        "name.",
        "CON",
        "con",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "LPT9",
    ],
)
def test_invalid_profile_names(bad_name: str) -> None:
    with pytest.raises(ValidationError):
        validate_profile_name(bad_name)


def test_ensure_within_directory_blocks_escape(tmp_path: Path) -> None:
    base = tmp_path / "profiles"
    base.mkdir()
    with pytest.raises(ValidationError):
        ensure_within_directory(base, base / ".." / "outside")
    with pytest.raises(ValidationError):
        ensure_within_directory(base, base)
    valid = ensure_within_directory(base, base / "p1")
    assert valid == (base / "p1").resolve()
