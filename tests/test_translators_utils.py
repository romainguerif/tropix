"""Unit tests for the translator shared helpers."""

from __future__ import annotations

import pytest

from tropix.parser.ast import EMPTY
from tropix.translators._utils import (
    clamp_epsilon,
    coerce_yes_no,
    is_empty,
    sanitize_color3,
    sanitize_float,
    sanitize_vec3,
)


# Real epsilon values observed in tests/fixtures/Retest.project.
_SENTINEL_VALUES = [8.89824524846259e-43, 1.8917529268385e-43, -1e-40, 0.0]
_REAL_VALUES = [0.5, 1.0, -1.0, 1.51999998092651, 100.0, -100.0]


@pytest.mark.parametrize("value", _SENTINEL_VALUES)
def test_clamp_epsilon_zeroes_sentinels(value: float) -> None:
    assert clamp_epsilon(value) == 0.0


@pytest.mark.parametrize("value", _REAL_VALUES)
def test_clamp_epsilon_preserves_real_values(value: float) -> None:
    assert clamp_epsilon(value) == value


def test_coerce_yes_no_yes() -> None:
    assert coerce_yes_no("yes") is True


def test_coerce_yes_no_no() -> None:
    assert coerce_yes_no("no") is False


def test_coerce_yes_no_bool_passthrough() -> None:
    assert coerce_yes_no(True) is True
    assert coerce_yes_no(False) is False


def test_coerce_yes_no_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        coerce_yes_no("maybe")
    with pytest.raises(ValueError):
        coerce_yes_no(1)


def test_is_empty_detects_sentinel() -> None:
    assert is_empty(EMPTY) is True
    assert is_empty(None) is False
    assert is_empty("") is False
    assert is_empty([]) is False


def test_sanitize_float_clamps() -> None:
    assert sanitize_float(8.89824524846259e-43) == 0.0
    assert sanitize_float(1.51999998092651) == 1.51999998092651
    assert sanitize_float(1) == 1.0  # int promotion


def test_sanitize_float_rejects_bool() -> None:
    with pytest.raises(TypeError):
        sanitize_float(True)


def test_sanitize_color3_from_fixture_values() -> None:
    # specular_color in the ASSM fixture
    assert sanitize_color3([1, 1, 1]) == (1.0, 1.0, 1.0)
    # base_color in the ASSM fixture
    assert sanitize_color3([0.0, 0.0, 0.0]) == (0.0, 0.0, 0.0)


def test_sanitize_color3_clamps_components() -> None:
    assert sanitize_color3([8.89824524846259e-43, 0.5, -1e-40]) == (0.0, 0.5, 0.0)


def test_sanitize_color3_rejects_wrong_arity() -> None:
    with pytest.raises(ValueError):
        sanitize_color3([1, 1])
    with pytest.raises(ValueError):
        sanitize_color3("rgb")


def test_sanitize_vec3_alias() -> None:
    assert sanitize_vec3([0.0, 0.0, 0.0]) == (0.0, 0.0, 0.0)
