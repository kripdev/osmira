"""Disabled sources (ADR 0031): the Core leaves them out of the configuration
and lists them in disabled_sources; an output choosing one shows an input
kept without a source (black, NO SIGNAL), and its camera is no longer driven."""

import pytest
from conftest import FakeSpawner, cam, core_config, until
from osmira_agent.core_client import CoreEvent
from test_instance import (
    PLAYER_STATUS,
    FakeCore,
    FakePlayer,
    make_agent,
    start_camera,
    two_outputs,
)
from test_pilot import SwitchCore, agent_with_pilot, control_config

from osmiracam import window
from osmiracam.config import InstanceConfig
from osmiracam.control.actions import SelectSource
from osmiracam.player_conf import display_slot

pytestmark = pytest.mark.anyio

CAMS = [("cam1", 1, True), ("cam2", 2, True)]


def with_disabled(config: dict, *source_ids: str, version: str = "sha256:v1") -> dict:
    config["disabled_sources"] = list(source_ids)
    config["version"] = version
    return config


# --- pure functions -----------------------------------------------------------------


def test_older_configurations_have_no_disabled_sources():
    assert InstanceConfig.from_json(core_config(CAMS)).disabled_sources == frozenset()
    config = InstanceConfig.from_json(with_disabled(core_config(CAMS), "cam3"))
    assert config.disabled_sources == {"cam3"}


def test_a_reserved_input_stays_without_a_source():
    previous = ["cam1", "cam2", "cam3", None]

    moved = window.assign(["cam1", "cam4"], previous, slots=4, used=3, reserved=2)

    assert moved == ["cam1", None, "cam4", None]


def test_the_blank_input_is_a_free_one_else_the_least_needed():
    assert window.blank_input(["cam1", "cam2", None, None], ["cam1", "cam2"], keep={1}) == 4
    assert window.blank_input(["cam1", "cam2", None, "cam4"], ["cam1"], keep={1}) == 3
    # No free input: the least needed source, never one on screen.
    full = ["cam1", "cam2", "cam3", "cam4"]
    assert window.blank_input(full, ["cam1", "cam3", "cam2"], keep={1}) == 4  # cam4 not wanted
    assert window.blank_input(full, ["cam4", "cam3", "cam2", "cam1"], keep={1}) == 2


def test_display_slot_of_a_disabled_source():
    config = InstanceConfig.from_json(with_disabled(core_config(CAMS), "cam3"))

    assert display_slot(config, 4, "cam3", ["cam1", "cam2", None, None]) == 4
    assert display_slot(config, 4, "cam3", ["cam1", "cam2", None, None], blank=3) == 3


# --- the instance -------------------------------------------------------------------


async def test_an_output_on_a_disabled_source_shows_nothing(settings):
    player = FakePlayer()
    core = FakeCore(with_disabled(core_config(CAMS), "cam3"))
    agent = make_agent(settings, core, FakeSpawner(), player)
    await agent.refresh()

    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam3"}))

    await until(lambda: player.selects[-1:] == [4])  # the 4th input: no source
    assert cam(agent).assignment[3] is None
    assert cam(agent).shown_source(1) is None
    assert cam(agent).selected[1] == "cam3"  # the choice stays


async def test_the_source_comes_back_when_enabled_again(settings):
    player = FakePlayer()
    core = FakeCore(with_disabled(core_config(CAMS), "cam3"))
    agent = make_agent(settings, core, FakeSpawner(), player)
    await agent.refresh()
    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam3"}))
    await until(lambda: player.selects[-1:] == [4])

    core.config = core_config([*CAMS, ("cam3", 3, True)], "sha256:v2")
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    await until(lambda: cam(agent).shown_source(1) == "cam3")
    assert player.selects[-1] == cam(agent).assignment.index("cam3") + 1


async def test_a_source_enabled_again_stays_loaded_while_it_decodes(settings):
    """Bench 2026-12-14: the other output's switch moved the window around
    what output 1 still showed (nothing) and emptied the input loading the
    source; output 1 then switched to an empty input."""
    player = FakePlayer()
    core = FakeCore(with_disabled(two_outputs(core_config(CAMS)), "cam3"))
    agent = make_agent(settings, core, FakeSpawner(), player)
    await agent.refresh()
    await agent.on_event(CoreEvent("select", {"output": 2, "source_id": "cam1"}))
    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam3"}))
    await until(lambda: cam(agent).shown_slots.get(1) == cam(agent)._blank)
    player.status = {**PLAYER_STATUS, "cameras": []}  # nothing decoded yet
    switched = len(player.output_selects)

    core.config = two_outputs(core_config([*CAMS, ("cam3", 3, True)], "sha256:v2"))
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    await until(lambda: len(player.output_selects) > switched)  # output 2 switched again
    assert "cam3" in cam(agent).assignment  # still loading for output 1
    player.status = PLAYER_STATUS  # decoded
    await until(lambda: cam(agent).shown_source(1) == "cam3")


async def test_the_blank_input_stays_empty_while_still_on_screen(settings):
    """Bench 2026-12-14: enabled again, the source loads elsewhere while
    output 1 still shows the blank input; that input was given at once to a
    neighbour (FR7-1), whose pictures appeared before the switch."""
    five = [("cam1", 1, True), ("cam2", 2, True), ("cam3", 3, True), ("cam4", 4, True)]
    player = FakePlayer()
    core = FakeCore(with_disabled(two_outputs(core_config(five)), "cam5"))
    agent = make_agent(settings, core, FakeSpawner(), player)
    await agent.refresh()
    await agent.on_event(CoreEvent("select", {"output": 2, "source_id": "cam2"}))
    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam5"}))
    await until(lambda: cam(agent).shown_slots.get(1) == cam(agent)._blank)
    blank = cam(agent).shown_slots[1]
    player.status = {**PLAYER_STATUS, "cameras": []}  # nothing decoded yet

    core.config = two_outputs(core_config([*five, ("cam5", 5, True)], "sha256:v2"))
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    await until(lambda: "cam5" in cam(agent).assignment)
    assert cam(agent).shown_slots[1] == blank
    assert cam(agent).assignment[blank - 1] is None  # still black on screen
    player.status = PLAYER_STATUS  # decoded
    await until(lambda: cam(agent).shown_source(1) == "cam5")
    await until(lambda: None not in cam(agent).assignment)  # then the window fills it


async def test_disabling_the_shown_source_blanks_its_output_only(settings):
    player = FakePlayer()
    core = FakeCore(two_outputs(core_config([*CAMS, ("cam3", 3, True)])))
    agent = make_agent(settings, core, FakeSpawner(), player)
    await agent.refresh()
    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam1"}))
    await agent.on_event(CoreEvent("select", {"output": 2, "source_id": "cam3"}))
    await until(lambda: cam(agent).shown_source(2) == "cam3")
    cam1_input = cam(agent).shown_slots[1]

    core.config = with_disabled(two_outputs(core_config(CAMS)), "cam3", version="sha256:v2")
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    await until(lambda: cam(agent).shown_source(2) is None and 2 in cam(agent).shown_slots)
    blank = cam(agent).shown_slots[2]
    assert cam(agent).assignment[blank - 1] is None
    assert cam(agent).shown_slots[1] == cam1_input  # output 1 untouched


async def test_the_player_starts_on_the_blank_input(settings):
    core = FakeCore(with_disabled(core_config(CAMS), "cam3"))
    agent = make_agent(settings, core, FakeSpawner(), FakePlayer())
    await agent.refresh()
    await agent.on_event(CoreEvent("select", {"output": 1, "source_id": "cam3"}))
    await until(lambda: cam(agent).shown_slots.get(1) == 4)

    core.config = with_disabled(core_config(CAMS), "cam3", version="sha256:v2")
    core.config["sources"][0]["media"]["latency_ms"] = 40  # rewrites the conf file
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    assert start_camera(settings) == "4"


async def test_the_camera_of_a_disabled_source_is_no_longer_driven(settings):
    core = SwitchCore(control_config())
    agent, pilot, *_ = agent_with_pilot(settings, core)
    await agent.refresh()
    await cam(agent).select("cam2", 1)
    await until(lambda: pilot.target == "cam2")

    config = control_config(version="sha256:v2")
    config["sources"] = [s for s in config["sources"] if s["id"] != "cam2"]
    core.config = with_disabled(config, "cam2", version="sha256:v2")
    await agent.on_event(CoreEvent("config_changed", {"version": "sha256:v2"}))

    await until(lambda: pilot.target is None)  # the old camera got its stop


async def test_the_gamepad_starts_again_from_the_first_source(settings):
    core = SwitchCore(with_disabled(control_config(), "cam9"))
    agent, pilot, *_ = agent_with_pilot(settings, core)
    await agent.refresh()
    await cam(agent).select("cam9", 1)
    await until(lambda: cam(agent).shown_slots.get(1) == 4)

    await cam(agent).gamepad_switch(SelectSource("next"))

    assert cam(agent).selected[1] == "cam1"
    await until(lambda: pilot.target == "cam1")
