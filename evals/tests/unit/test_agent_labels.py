"""Every code Jejak Agen can show has Indonesian text in the web app.

The codes are read from the agent's source, so adding a check, a rejection or a
screener rule without a label fails here. The page would show a general
sentence instead of the code, which hides what happened."""

import ast
import re
from pathlib import Path

import pytest

from apps.main_api.agent.screener import _RULES
from apps.main_api.agent.trace import SCREENER_REJECTION

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
AGENT = ROOT / "apps" / "main_api" / "agent"
STRINGS = (ROOT / "apps" / "frontend" / "lib" / "agent" / "strings.ts").read_text(encoding="utf-8")


def labels(name: str) -> set[str]:
    """The keys of `name: { ... } as Record<string, string>` inside `trace`."""
    trace = STRINGS[STRINGS.index("\n  trace: {"):]
    block = re.search(rf"\n    {name}: {{\n(.*?)\n    }} as Record", trace, re.DOTALL)
    assert block, f"no `{name}` labels in strings.ts"
    return set(re.findall(r"^      (\w+): ['\"`]\S", block.group(1), re.MULTILINE))


def _calls(path: Path, name: str):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name:
            yield node


def rejection_codes() -> set[str]:
    found = {SCREENER_REJECTION}
    for path in AGENT.glob("*.py"):
        for call in _calls(path, "err"):
            code = call.args[0]
            assert isinstance(code, ast.Constant), f"{path.name}:{call.lineno}: give err() a literal code"
            found.add(code.value)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg == "rejection_code" and isinstance(node.value, ast.Constant):
                found.add(node.value.value)
    return found - {None}


def gate_checks() -> set[str]:
    path = AGENT / "gate.py"
    found = {call.args[0].value for call in _calls(path, "check")}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Dict):
            found |= {value.value for key, value in zip(node.keys, node.values)
                      if isinstance(key, ast.Constant) and key.value == "check" and isinstance(value, ast.Constant)}
    return found


def gate_failures() -> set[str]:
    return {call.args[0].value for call in _calls(AGENT / "gate.py", "skip")} | {"single_run"}


def test_the_codes_are_found_in_the_source():
    """Guards the scan itself: an empty set would pass every test below."""
    assert {"PRICE_ABOVE_CAP", "TURN_FINISHED", "MANDATE_NOT_ACTIVE", SCREENER_REJECTION} <= rejection_codes()
    assert {"kill_switch", "event_age", "single_run"} <= gate_checks()
    assert {"kill_switch", "max_turns"} <= gate_failures()


@pytest.mark.parametrize("name,codes", [
    ("codes", rejection_codes()),
    ("checks", gate_checks()),
    ("gateChecks", gate_failures()),
    ("rules", {rule for rule, _ in _RULES}),
])
def test_every_code_has_a_label(name, codes):
    assert codes - labels(name) == set()
