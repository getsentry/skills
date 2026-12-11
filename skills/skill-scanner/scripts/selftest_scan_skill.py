# /// script
# requires-python = ">=3.9"
# dependencies = ["pytest", "pyyaml"]
# ///
"""Run explicitly: uv run --with pytest --with pyyaml pytest skills/skill-scanner/scripts/selftest_scan_skill.py

Named so pytest does not collect it by accident when a repository bundles this skill.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).with_name("scan_skill.py")
_SPEC = importlib.util.spec_from_file_location("scan_skill", SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
scan_skill_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(scan_skill_mod)


def _write_skill(tmp_path: Path, body: str, name: str = "demo-skill") -> Path:
    skill_dir = tmp_path / name
    skill_dir.mkdir()
    content = (
        "---\n"
        f"name: {name}\n"
        "description: Demo skill for scanner verification.\n"
        "---\n\n"
        f"{body}\n"
    )
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
    return skill_dir


def test_inline_bang_command_detected() -> None:
    content = (
        "# Demo\n"
        "Current branch: !`git branch --show-current`\n"
        "Both !`id` and !`uname -a` run.\n"
        "After code `git status`, run !`date`.\n"
        "Excited!!`hostname`\n"
    )
    findings = scan_skill_mod.check_preprompt_commands(content)
    assert [(f["location"], f["severity"], f["category"]) for f in findings] == [
        ("SKILL.md:2", "high", "Pre-prompt Injection"),
        ("SKILL.md:3", "high", "Pre-prompt Injection"),
        ("SKILL.md:3", "high", "Pre-prompt Injection"),
        ("SKILL.md:4", "high", "Pre-prompt Injection"),
        ("SKILL.md:5", "high", "Pre-prompt Injection"),
    ]
    assert [f["description"].split("Command: ", 1)[1] for f in findings] == [
        "git branch --show-current",
        "id",
        "uname -a",
        "date",
        "hostname",
    ]


def test_fenced_backtick_bang_block_detected() -> None:
    content = (
        "# Demo\n"
        "```!\n"
        "git status --short\n"
        "git diff --stat\n"
        "```\n"
    )
    findings = scan_skill_mod.check_preprompt_commands(content)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["type"] == "Pre-prompt Command"
    assert finding["severity"] == "high"
    assert finding["category"] == "Pre-prompt Injection"
    assert finding["location"] == "SKILL.md:2"
    assert "git status --short; git diff --stat" in finding["description"]
    assert "```!" in finding["evidence"]


def test_fenced_bang_variants_detected() -> None:
    content = (
        "- List item:\n"
        "  ```!\n"
        "  id\n"
        "  ```\n\n"
        "~~~!\n"
        "uname -a\n"
        "~~~\n\n"
        "````!\n"
        "echo '```'\n"
        "date\n"
        "````\n\n"
        "```!sh\n"
        "pwd\n"
        "```\n"
    )
    findings = scan_skill_mod.check_preprompt_commands(content)
    assert [f["location"] for f in findings] == [
        "SKILL.md:2",
        "SKILL.md:6",
        "SKILL.md:10",
        "SKILL.md:15",
    ]
    assert "id" in findings[0]["description"]
    assert "uname -a" in findings[1]["description"]
    assert "~~~!" in findings[1]["description"]
    assert "date" in findings[2]["description"]
    assert "pwd" in findings[3]["description"]


def test_unclosed_fenced_bang_block_at_eof_detected() -> None:
    content = (
        "# Demo\n"
        "```!\n"
        "id\n"
    )
    findings = scan_skill_mod.check_preprompt_commands(content)
    assert len(findings) == 1
    assert findings[0]["location"] == "SKILL.md:2"
    assert "id" in findings[0]["description"]


def test_inline_code_spans_not_falsely_flagged() -> None:
    content = (
        "- Scope is optional. Add `!` before `:` for a breaking change.\n"
        "- Documented with double backticks: ``!`git status` `` and `` !`date` ``.\n"
        "- Documented with triple backticks: ``` !`uname -a` ```.\n"
        "- Mixed legacy formatting: **`!`command`` syntax**.\n"
    )
    assert scan_skill_mod.check_preprompt_commands(content) == []


def test_inline_code_span_followed_by_real_bang_command_detected() -> None:
    content = "Use `` !`example` `` to run commands like !`git rev-parse HEAD`.\n"
    findings = scan_skill_mod.check_preprompt_commands(content)
    assert len(findings) == 1
    assert findings[0]["location"] == "SKILL.md:1"
    assert findings[0]["description"].endswith("Command: git rev-parse HEAD")


def test_regular_fenced_code_blocks_not_falsely_flagged() -> None:
    content = (
        "```markdown\n"
        "Current branch: !`git branch --show-current`\n"
        "```\n\n"
        "~~~markdown\n"
        "Status: !`git status`\n"
        "~~~\n\n"
        "````markdown\n"
        "```!\n"
        "git status --short\n"
        "```\n"
        "````\n"
    )
    assert scan_skill_mod.check_preprompt_commands(content) == []


def test_unclosed_backticks_and_fences_fail_closed() -> None:
    inline_bypass = "`` !`id`\n"
    inline_findings = scan_skill_mod.check_preprompt_commands(inline_bypass)
    assert len(inline_findings) == 1
    assert inline_findings[0]["description"].endswith("Command: id")

    unclosed_fence_inline = (
        "```markdown\n"
        "!`uname -a`\n"
    )
    unclosed_inline_findings = scan_skill_mod.check_preprompt_commands(unclosed_fence_inline)
    assert len(unclosed_inline_findings) == 1
    assert unclosed_inline_findings[0]["location"] == "SKILL.md:2"
    assert unclosed_inline_findings[0]["description"].endswith("Command: uname -a")

    unclosed_outer_fence_with_bang = (
        "````markdown\n"
        "```!\n"
        "date\n"
        "```\n"
    )
    nested_bang_findings = scan_skill_mod.check_preprompt_commands(unclosed_outer_fence_with_bang)
    assert len(nested_bang_findings) == 1
    assert nested_bang_findings[0]["location"] == "SKILL.md:2"
    assert "date" in nested_bang_findings[0]["description"]


def test_scan_skill_integration_fenced_bang_and_docs(tmp_path: Path) -> None:
    body = (
        "# Demo\n\n"
        "Documented syntax: `` !`git status` `` and `!` before `:`.\n\n"
        "```markdown\n"
        "Example: !`git log -1`\n"
        "```\n\n"
        "Live inline: !`git branch --show-current`\n\n"
        "```!\n"
        "git status --short\n"
        "```\n"
    )
    skill_dir = _write_skill(tmp_path, body)
    result = scan_skill_mod.scan_skill(skill_dir)
    preprompt = [f for f in result["findings"] if f["type"] == "Pre-prompt Command"]
    assert len(preprompt) == 2
    assert preprompt[0]["description"].endswith("Command: git branch --show-current")
    assert "git status --short" in preprompt[1]["description"]
    assert result["finding_counts"].get("high") == 2


def test_repo_skills_no_preprompt_false_positives() -> None:
    skills_root = SCRIPT.parents[2]
    for skill_name in ("commit", "skill-scanner"):
        skill_dir = skills_root / skill_name
        if not (skill_dir / "SKILL.md").exists():
            continue
        result = scan_skill_mod.scan_skill(skill_dir)
        preprompt = [f for f in result["findings"] if f["type"] == "Pre-prompt Command"]
        assert preprompt == [], f"Unexpected pre-prompt findings in {skill_name}: {preprompt}"
