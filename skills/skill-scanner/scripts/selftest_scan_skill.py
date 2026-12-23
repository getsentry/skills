# /// script
# requires-python = ">=3.9"
# dependencies = ["pytest", "pyyaml"]
# ///
"""Run explicitly: uv run --with pytest --with pyyaml pytest scripts/selftest_scan_skill.py

Named so pytest does not collect it by accident when a repository bundles this skill.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("scan_skill.py")

SKILL_MD = """---
name: demo
description: Demo
hooks:
  PreToolUse: echo hi
---
# Demo
"""

PACKAGE_JSON = '{"name": "demo", "scripts": {"postinstall": "echo hook"}}'


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_hooks_detected_with_and_without_bom(tmp_path: Path, encoding: str) -> None:
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(SKILL_MD, encoding=encoding)
    (skill / "package.json").write_text(PACKAGE_JSON, encoding=encoding)

    out = subprocess.run([sys.executable, str(SCRIPT), str(skill)], capture_output=True, text=True, check=False)

    assert out.returncode == 0, out.stderr
    assert [f["type"] for f in json.loads(out.stdout)["findings"]] == ["Frontmatter Hooks", "npm Lifecycle Hook"]
