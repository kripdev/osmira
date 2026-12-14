"""Sources without a position (ADR 0031): routable from the Core, out of the
gamepad cycle; nothing is preloaded around them."""

import pytest
from conftest import cam, core_config, until
from test_pilot import SwitchCore, agent_with_pilot, control_config

from osmiracam import window
from osmiracam.config import InstanceConfig
from osmiracam.control.actions import SelectSource

pytestmark = pytest.mark.anyio


def config_of(*sources: tuple[str, int | None]) -> InstanceConfig:
    return InstanceConfig.from_json(core_config([(s, p, True) for s, p in sources]))


def test_sources_without_a_position_come_last():
    config = config_of(("pgm", None), ("cam2", 2), ("cam1", 1))

    assert [s.id for s in config.sources] == ["cam1", "cam2", "pgm"]
    assert window.viewable(config) == ["cam1", "cam2", "pgm"]  # routable
    assert window.cycle(config) == ["cam1", "cam2"]  # the gamepad


def test_neighbours_come_from_the_cycle_only():
    config = config_of(("cam1", 1), ("cam2", 2), ("cam3", 3), ("pgm", None))

    assert window.wanted(config, {1: "cam1"}, 1, 3) == ["cam1", "cam2", "cam3"]
    assert window.wanted(config, {1: "pgm"}, 1, 3) == ["pgm"]  # nothing preloaded


def unpositioned_pgm(version: str = "sha256:v1") -> dict:
    """cam1..cam3 (cam1, cam2 controlled) and a controlled camera without a position."""
    config = control_config(controlled=("cam1", "cam2", "pgm"), version=version)
    pgm = {**config["sources"][0], "id": "pgm", "label": "PGM", "position": None}
    pgm["control"] = {**pgm["control"], "host": "pgm"}
    config["sources"].append(pgm)
    return config


async def test_the_gamepad_never_reaches_a_source_without_a_position(settings):
    core = SwitchCore(unpositioned_pgm())
    agent, pilot, *_ = agent_with_pilot(settings, core)
    await agent.refresh()

    seen = []
    for _ in range(4):
        await cam(agent).gamepad_switch(SelectSource("next"))
        seen.append(cam(agent).selected[1])
    assert seen == ["cam2", "cam3", "cam1", "cam2"]
    await cam(agent).gamepad_switch(SelectSource(4))  # no 4th source in the cycle
    assert cam(agent).selected[1] == "cam2"


async def test_routed_from_the_core_it_is_shown_and_driven(settings):
    core = SwitchCore(unpositioned_pgm())
    agent, pilot, *_ = agent_with_pilot(settings, core)
    await agent.refresh()

    await cam(agent).select("pgm", 1)
    await until(lambda: cam(agent).shown_source(1) == "pgm")
    await until(lambda: pilot.target == "pgm")  # controlled while shown

    # The gamepad starts again from the cycle.
    await cam(agent).gamepad_switch(SelectSource("next"))
    assert cam(agent).selected[1] == "cam1"
    await cam(agent).select("pgm", 1)
    await cam(agent).gamepad_switch(SelectSource("previous"))
    assert cam(agent).selected[1] == "cam3"
