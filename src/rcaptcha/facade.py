"""Public ``RCaptcha`` facade — the main entry point for library users."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from rcaptcha.adapters.base import BaseAdapter
from rcaptcha.adapters.factory import build_adapter
from rcaptcha.core.audit import AuditLogger
from rcaptcha.core.browser import PageLike, PlaywrightPage, StaticHtmlPage
from rcaptcha.core.config import ClientConfig, load_config
from rcaptcha.core.errors import NoSolverError
from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha, SolveResult
from rcaptcha.detectors import default_detectors
from rcaptcha.detectors.base import BaseDetector
from rcaptcha.solvers.adapter_solver import AdapterSolver
from rcaptcha.solvers.base import SolveContext
from rcaptcha.strategies.registry import SolverRegistry, default_registry

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

_VENDOR_TYPES = (
    CaptchaType.RECAPTCHA_V2,
    CaptchaType.RECAPTCHA_V3,
    CaptchaType.HCAPTCHA,
    CaptchaType.TURNSTILE,
)


class RCaptcha:
    """Top-level orchestrator: detect + solve, gated by the client config."""

    def __init__(
        self,
        config: ClientConfig,
        *,
        detectors: list[BaseDetector] | None = None,
        registry: SolverRegistry | None = None,
        adapter: BaseAdapter | None = None,
    ) -> None:
        self.config = config
        self.detectors = detectors or default_detectors()
        self.registry = registry or default_registry()
        self.audit = AuditLogger(config.audit, client=config.client)

        # Build the adapter from config when running in adapter mode.
        # Caller may pass a pre-built adapter (mostly for tests).
        if adapter is not None:
            self.adapter: BaseAdapter | None = adapter
        elif config.mode == "adapter":
            self.adapter = build_adapter(config.adapter)
        else:
            self.adapter = None

        if self.adapter is not None:
            self._install_adapter_solvers(self.adapter)

    def _install_adapter_solvers(self, adapter: BaseAdapter) -> None:
        for vendor_type in _VENDOR_TYPES:
            if adapter.supports(vendor_type):
                self.registry.register(AdapterSolver(vendor_type, adapter))

    # ----- Constructors -----

    @classmethod
    def from_config(cls, path: str | Path) -> RCaptcha:
        return cls(load_config(path))

    # ----- Detect -----

    def detect(self, page: Page | PageLike) -> list[CaptchaInfo]:
        """Detect every captcha visible on the page.

        Accepts either a Playwright ``Page`` or a ``PageLike`` (used in tests).
        Filters out detector types disabled in the config.
        """
        page_like = self._wrap_page(page)
        self.config.assert_url_allowed(page_like.url())

        all_results: list[CaptchaInfo] = []
        for detector in self.detectors:
            if not self._detector_enabled(detector.type):
                continue
            try:
                found = detector.detect(page_like)
            except Exception as e:  # noqa: BLE001 — surface in audit, keep going
                self.audit.log(
                    "detect_error",
                    detector=type(detector).__name__,
                    url=page_like.url(),
                    error=str(e),
                )
                continue
            for info in found:
                self.audit.log(
                    "detect",
                    type=info.type.value,
                    selector=info.selector,
                    url=page_like.url(),
                    confidence=info.confidence,
                )
                all_results.append(info)
        return all_results

    # ----- Solve -----

    def solve_all(
        self,
        page: Page | PlaywrightPage,
        infos: list[CaptchaInfo] | None = None,
        *,
        dry_run: bool = False,
    ) -> SolveResult:
        """Solve every detected captcha. Requires a live Playwright page."""
        pw_page = page if isinstance(page, PlaywrightPage) else PlaywrightPage(page)
        self.config.assert_url_allowed(pw_page.url())

        if infos is None:
            infos = self.detect(pw_page)

        ctx = SolveContext(page=pw_page, config=self.config, dry_run=dry_run)
        result = SolveResult()

        for info in infos:
            try:
                solver = self.registry.get(info.type)
            except NoSolverError as e:
                solved = SolvedCaptcha(
                    info=info,
                    success=False,
                    reason=str(e),
                )
            else:
                solved = solver.solve(info, ctx)

            redact = self.config.audit.redact_inputs
            self.audit.log(
                "solve",
                type=info.type.value,
                selector=info.selector,
                url=pw_page.url(),
                success=solved.success,
                value="<redacted>" if redact else solved.value,
                token=("<redacted>" if solved.token and redact else solved.token),
                reason=solved.reason,
                duration_ms=solved.duration_ms,
                dry_run=dry_run,
            )
            result.append(solved)

        return result

    # ----- Helpers -----

    def _detector_enabled(self, type_: CaptchaType) -> bool:
        toggles = self.config.detectors
        mapping = {
            CaptchaType.MATH: toggles.math.enabled,
            CaptchaType.RECAPTCHA_V2: toggles.recaptcha_v2.enabled,
            CaptchaType.RECAPTCHA_V3: toggles.recaptcha_v3.enabled,
            CaptchaType.HCAPTCHA: toggles.hcaptcha.enabled,
            CaptchaType.TURNSTILE: toggles.turnstile.enabled,
            CaptchaType.IMAGE_OCR: toggles.image_ocr.enabled,
            CaptchaType.SLIDER: toggles.slider.enabled,
        }
        return mapping.get(type_, True)

    @staticmethod
    def _wrap_page(page: Page | PageLike) -> PageLike:
        if isinstance(page, (PlaywrightPage, StaticHtmlPage)):
            return page
        # Treat anything with .content() and .url as a Playwright page.
        if hasattr(page, "content") and hasattr(page, "url"):
            return PlaywrightPage(page)  # type: ignore[arg-type]
        if isinstance(page, PageLike):
            return page
        raise TypeError(f"Unsupported page type: {type(page).__name__}")
