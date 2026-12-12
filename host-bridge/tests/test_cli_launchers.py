"""Keep the allowlisted launcher presets aligned without importing host-bridge state."""

import ast
from pathlib import Path


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def _launcher_commands() -> set[str]:
    tree = ast.parse(APP_PATH.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "LAUNCHER_COMMANDS"
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("LAUNCHER_COMMANDS assignment not found")


def test_full_access_and_legacy_cli_launchers_are_allowlisted():
    commands = _launcher_commands()

    assert {
        "IS_SANDBOX=1 claude --dangerously-skip-permissions",
        "codex --dangerously-bypass-approvals-and-sandbox",
        "agy --dangerously-skip-permissions",
    } <= commands
    assert {
        "claude --permission-mode auto",
        "codex --sandbox workspace-write --ask-for-approval never",
        "agy --sandbox --mode auto",
    } <= commands
