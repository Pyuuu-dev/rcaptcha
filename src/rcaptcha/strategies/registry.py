"""Solver registry.

Maps each ``CaptchaType`` to the solver instance responsible for it.
Tests and advanced users can construct a custom ``SolverRegistry`` to
swap in their own solvers (e.g. a 2Captcha adapter in M3).
"""

from __future__ import annotations

from rcaptcha.core.errors import NoSolverError
from rcaptcha.core.types import CaptchaType
from rcaptcha.solvers.base import BaseSolver
from rcaptcha.solvers.math_solver import MathSolver
from rcaptcha.solvers.ocr_solver import ImageOCRSolver
from rcaptcha.solvers.slider_solver import SliderSolver
from rcaptcha.solvers.testkey_injector import (
    HCaptchaTestKeyInjector,
    ReCaptchaV2TestKeyInjector,
    ReCaptchaV3TestKeyInjector,
    TurnstileTestKeyInjector,
)


class SolverRegistry:
    def __init__(self, solvers: dict[CaptchaType, BaseSolver] | None = None) -> None:
        self._by_type: dict[CaptchaType, BaseSolver] = dict(solvers or {})

    def register(self, solver: BaseSolver) -> None:
        self._by_type[solver.type] = solver

    def get(self, type_: CaptchaType) -> BaseSolver:
        try:
            return self._by_type[type_]
        except KeyError as e:
            raise NoSolverError(f"No solver registered for type {type_.value!r}") from e

    def has(self, type_: CaptchaType) -> bool:
        return type_ in self._by_type

    def types(self) -> list[CaptchaType]:
        return list(self._by_type.keys())


def default_registry() -> SolverRegistry:
    """Return the registry shipped with M2 (math + testkeys + OCR + slider)."""
    registry = SolverRegistry()
    registry.register(MathSolver())
    registry.register(ReCaptchaV2TestKeyInjector())
    registry.register(ReCaptchaV3TestKeyInjector())
    registry.register(HCaptchaTestKeyInjector())
    registry.register(TurnstileTestKeyInjector())
    registry.register(ImageOCRSolver())
    registry.register(SliderSolver())
    return registry
