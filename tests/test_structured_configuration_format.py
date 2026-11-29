"""Keep readable structured configuration compatible with existing generated files."""

from __future__ import annotations

import json
import tomllib
from dataclasses import asdict
from pathlib import Path

from atcoder_env.structured_constraints import StructuredConstraints


def test_readable_recipe_round_trips_quotes_and_keeps_legacy_files_compatible(tmp_path: Path):
    steps = [
        {"op": "line", "fields": [{"name": "N", "lo": 1, "hi": 3}]},
        {"op": "line", "fields": [{"literal": "single''' double\" slash\\ newline\n雪"}]},
    ]
    model = StructuredConstraints("N", 1, 3, steps)
    text = model.to_toml()
    assert "\n  {\n" in text
    configuration = tmp_path / "constraints.toml"
    configuration.write_text(text)
    assert asdict(StructuredConstraints.from_toml(configuration)) == asdict(model)
    data = tomllib.loads(text)
    readable = "steps = '''\n" + data["structured"]["steps"].strip() + "\n'''"
    legacy = "steps = " + json.dumps(json.dumps(steps, ensure_ascii=True, separators=(",", ":")))
    assert readable in text
    configuration.write_text(text.replace(readable, legacy))
    assert asdict(StructuredConstraints.from_toml(configuration)) == asdict(model)
