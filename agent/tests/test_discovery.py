"""Adapter discovery, and the rule that the agent never imports a module."""

import re
from importlib.metadata import EntryPoint
from pathlib import Path

from osmira_agent.discovery import GROUP, discover
from osmira_agent.testing import FakeAdapter

AGENT_SRC = Path(__file__).parents[1] / "src" / "osmira_agent"


def test_discovery_loads_adapters_and_skips_broken_ones():
    points = [
        EntryPoint("fake", "osmira_agent.testing:FakeAdapter", GROUP),
        EntryPoint("broken", "no_such_module:Adapter", GROUP),
    ]

    assert discover(points) == {"fake": FakeAdapter}


def test_the_agent_imports_no_module():
    """Modules depend on the agent, never the reverse (ADR 0019): the agent
    does not even name one."""
    pattern = re.compile(r"^\s*(from|import)\s+(osmiracam|osmiraview)\b", re.MULTILINE)
    for path in AGENT_SRC.rglob("*.py"):
        assert not pattern.search(path.read_text()), path
    for path in AGENT_SRC.rglob("*.py"):
        assert '"osmiracam"' not in path.read_text(), path
