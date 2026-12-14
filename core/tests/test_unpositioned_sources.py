"""Sources without a position on an instance (ADR 0031): routable from the
Core, out of the gamepad cycle, after the positioned ones."""

import pytest
from conftest import add_node_instance, instance_config


@pytest.fixture
def setup(client):
    add_node_instance(client, {"id": "panelTest", "label": "Cadreur 1"})
    for source_id, label in (("cam1", "CAM 1"), ("cam2", "CAM 2"), ("pgm", "PGM"), ("mv", "MV")):
        client.post(
            "/api/sources", json={"id": source_id, "label": label, "media": {"srt_url": "srt://m"}}
        )
    return client


def right(client, source_id: str, position: int | None):
    return client.put(
        f"/api/instances/panelTest/rights/{source_id}",
        json={"position": position, "decode": True, "view": True, "control": False},
    )


def test_several_sources_without_a_position(setup):
    assert right(setup, "pgm", None).status_code == 200
    assert right(setup, "mv", None).status_code == 200
    assert right(setup, "cam2", 2).status_code == 200
    assert right(setup, "cam1", 2).status_code == 409  # a number stays unique

    rights = setup.get("/api/instances/panelTest/rights").json()
    assert [(r["source_id"], r["position"]) for r in rights] == [
        ("cam2", 2),
        ("mv", None),  # by label after the positioned ones
        ("pgm", None),
    ]


def test_the_instance_gets_null_positions_last(setup):
    right(setup, "pgm", None)
    right(setup, "cam1", 10)
    config = instance_config(setup.get("/api/nodes/panelTest/config").json())
    assert [(s["id"], s["position"]) for s in config["sources"]] == [("cam1", 10), ("pgm", None)]


def test_a_source_without_a_position_is_routable(setup):
    right(setup, "pgm", None)
    response = setup.put("/api/instances/panelTest/outputs/1/selection", json={"source_id": "pgm"})
    assert response.status_code == 200, response.text


def test_a_dash_in_the_form_means_no_position(setup):
    save = "/instances/panelTest/sources/{}"
    setup.post(save.format("cam1"), data={"position": "", "picture": "true"})  # next one
    setup.post(save.format("pgm"), data={"position": "-", "picture": "true"})
    setup.post(save.format("cam2"), data={"position": "", "picture": "true"})

    rights = {
        r["source_id"]: r["position"] for r in setup.get("/api/instances/panelTest/rights").json()
    }
    assert rights == {"cam1": 10, "pgm": None, "cam2": 20}

    html = setup.get("/instances/panelTest").text
    assert 'value="-"' in html
    rows = [html.index(f'title="{s}">') for s in ("cam1", "cam2", "pgm", "mv")]
    assert rows == sorted(rows)  # positions, then no position, then no right
