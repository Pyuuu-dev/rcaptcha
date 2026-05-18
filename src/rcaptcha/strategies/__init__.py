"""Strategy registry: maps a captcha type to the solver that handles it."""

from rcaptcha.strategies.registry import SolverRegistry, default_registry

__all__ = ["SolverRegistry", "default_registry"]
