"""Tests for the SolverRegistry."""

from __future__ import annotations

import pytest

from rcaptcha.core.errors import NoSolverError
from rcaptcha.core.types import CaptchaType
from rcaptcha.solvers.math_solver import MathSolver
from rcaptcha.strategies.registry import SolverRegistry, default_registry


def test_default_registry_has_m2_types() -> None:
    registry = default_registry()
    for t in (
        CaptchaType.MATH,
        CaptchaType.RECAPTCHA_V2,
        CaptchaType.RECAPTCHA_V3,
        CaptchaType.HCAPTCHA,
        CaptchaType.TURNSTILE,
        CaptchaType.IMAGE_OCR,
        CaptchaType.SLIDER,
    ):
        assert registry.has(t), f"missing solver for {t}"
        assert registry.get(t).type is t


def test_registry_register_overrides_existing() -> None:
    registry = default_registry()
    new_math = MathSolver()
    registry.register(new_math)
    assert registry.get(CaptchaType.MATH) is new_math


def test_registry_unknown_type_raises() -> None:
    registry = SolverRegistry()
    with pytest.raises(NoSolverError):
        registry.get(CaptchaType.MATH)


def test_registry_types_listing() -> None:
    registry = default_registry()
    types = registry.types()
    assert CaptchaType.MATH in types
    assert CaptchaType.IMAGE_OCR in types
    assert CaptchaType.SLIDER in types
    assert CaptchaType.UNKNOWN not in types
