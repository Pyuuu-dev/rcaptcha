"""Solvers turn detected captchas into form submissions or injected tokens."""

from rcaptcha.solvers.base import BaseSolver, SolveContext
from rcaptcha.solvers.math_solver import MathSolver
from rcaptcha.solvers.ocr_solver import ImageOCRSolver
from rcaptcha.solvers.slider_solver import SliderSolver
from rcaptcha.solvers.testkey_injector import (
    HCaptchaTestKeyInjector,
    ReCaptchaV2TestKeyInjector,
    ReCaptchaV3TestKeyInjector,
    TurnstileTestKeyInjector,
)

__all__ = [
    "BaseSolver",
    "HCaptchaTestKeyInjector",
    "ImageOCRSolver",
    "MathSolver",
    "ReCaptchaV2TestKeyInjector",
    "ReCaptchaV3TestKeyInjector",
    "SliderSolver",
    "SolveContext",
    "TurnstileTestKeyInjector",
]
