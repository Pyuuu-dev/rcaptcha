"""Base class & shared context for solvers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from rcaptcha.core.browser import PlaywrightPage
from rcaptcha.core.config import ClientConfig
from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha


@dataclass
class SolveContext:
    """Per-call context passed to every solver.

    Carries the live page, client config, and a flag telling the solver
    whether it is allowed to mutate the form (vs. read-only dry run).
    """

    page: PlaywrightPage
    config: ClientConfig
    dry_run: bool = False


class BaseSolver(ABC):
    """A solver acts on a detected captcha to produce a SolvedCaptcha."""

    type: CaptchaType
    """The captcha type this solver handles."""

    @abstractmethod
    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        """Solve a single captcha. Must always return a SolvedCaptcha."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(type={self.type.value})"
