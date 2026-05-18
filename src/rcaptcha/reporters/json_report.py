"""JSON reporter for scenario results."""

from __future__ import annotations

import json
from pathlib import Path

from rcaptcha.scenario.engine import ScenarioResult


class JsonReporter:
    """Render scenario results as a JSON document."""

    def render(self, results: list[ScenarioResult]) -> str:
        return json.dumps(
            {"scenarios": [r.to_dict() for r in results]},
            ensure_ascii=False,
            indent=2,
        )

    def write(self, results: list[ScenarioResult], path: str | Path) -> None:
        Path(path).write_text(self.render(results), encoding="utf-8")
