"""Disabled sources (ADR 0031): kept with their rights and matrix choices,
given to no instance, neither pulled nor generated."""

import pytest
from conftest import add_node_instance, instance_config

SRT = "192.168.104.253:8890"
PULL = "srt://192.168.105.56:2020"


@pytest.fixture
def setup(client):
    """panelTest (an OsmiraCam instance) with view on cam1 and cam2; the
    MediaMTX PC with a media server read by its agent and an osmirabars instance."""
    add_node_instance(client, {"id": "panelTest", "label": "Cadreur 1", "outputs": 1})
    client.post("/api/nodes", json={"id": "mtx-pc", "label": "PC MediaMTX", "max_decoders": 0})
    for body in (
        {"id": "mtx", "label": "MediaMTX", "module": "mediamtx", "settings": {"srt_address": SRT}},
        {"id": "gen", "label": "Bars", "module": "osmirabars", "settings": {}},
    ):
        assert client.post("/api/instances", json={**body, "node_id": "mtx-pc"}).status_code == 201
    for n in (1, 2):
        client.post(
            "/api/sources",
            json={"id": f"cam{n}", "label": f"CAM {n}", "media": {"srt_url": "srt://m"}},
        )
        client.put(
            f"/api/instances/panelTest/rights/cam{n}",
            json={"position": n, "decode": True, "view": True},
        )
    return client


def body(client, source_id: str, **changes: object) -> dict:
    """PUT body of a stored source, with `changes`."""
    stored = client.get(f"/api/sources/{source_id}").json()
    media = {k: v for k, v in stored["media"].items() if not k.startswith("srt_url_")}
    if not stored["media"]["srt_url_overridden"]:
        media.pop("srt_url")
    control = {k: v for k, v in stored["control"].items() if k != "password_set"}
    result = {"label": stored["label"], "enabled": stored["enabled"], "media": media}
    result["control"] = control
    if stored["generator"]:
        result["generator"] = {k: v for k, v in stored["generator"].items() if k != "runtime"}
    return {**result, **changes}


def set_enabled(client, source_id: str, enabled: bool) -> None:
    response = client.put(
        f"/api/sources/{source_id}", json=body(client, source_id, enabled=enabled)
    )
    assert response.status_code == 200, response.text


def config(client, node_id: str, instance_id: str) -> dict:
    return instance_config(client.get(f"/api/nodes/{node_id}/config").json(), instance_id)


def test_a_source_is_enabled_by_default(setup):
    assert setup.get("/api/sources/cam1").json()["enabled"] is True


def test_a_disabled_source_keeps_its_rights_and_selections(setup):
    setup.put("/api/instances/panelTest/outputs/1/selection", json={"source_id": "cam1"})
    set_enabled(setup, "cam1", False)

    assert setup.get("/api/sources/cam1").json()["enabled"] is False
    assert [r["source_id"] for r in setup.get("/api/instances/panelTest/rights").json()] == [
        "cam1",
        "cam2",
    ]
    outputs = setup.get("/api/instances/panelTest/outputs").json()
    assert outputs == [{"output": 1, "source_id": "cam1"}]


def test_a_disabled_source_is_given_to_no_instance(setup):
    before = config(setup, "panelTest", "panelTest")
    assert "disabled_sources" not in before or before["disabled_sources"] == []

    set_enabled(setup, "cam1", False)
    after = config(setup, "panelTest", "panelTest")
    assert [s["id"] for s in after["sources"]] == ["cam2"]
    assert after["disabled_sources"] == ["cam1"]
    assert after["version"] != before["version"]

    set_enabled(setup, "cam1", True)  # back as it was, same version
    assert config(setup, "panelTest", "panelTest")["version"] == before["version"]


def test_disabled_sources_are_listed_only_to_instances_that_may_view_them(setup):
    setup.put(
        "/api/instances/panelTest/rights/cam2",
        json={"position": 2, "decode": False, "view": False, "control": False},
    )
    set_enabled(setup, "cam2", False)
    assert config(setup, "panelTest", "panelTest")["disabled_sources"] == []


def test_a_disabled_source_cannot_be_selected(setup):
    set_enabled(setup, "cam2", False)
    response = setup.put("/api/instances/panelTest/outputs/1/selection", json={"source_id": "cam2"})
    assert response.status_code == 409
    assert "disabled" in response.json()["detail"]


def test_the_cells_of_a_disabled_source_are_inert(setup):
    setup.put("/api/instances/panelTest/outputs/1/selection", json={"source_id": "cam1"})
    set_enabled(setup, "cam1", False)
    matrix = setup.get("/api/matrix").json()
    assert {s["source_id"]: s["enabled"] for s in matrix["sources"]} == {
        "cam1": False,
        "cam2": True,
    }
    [dest] = matrix["destinations"]
    assert dest["cells"]["cam1"] == "disabled"
    assert dest["selected"] == "cam1"  # the choice stays

    html = setup.get("/routing/grid").text
    assert 'title="CAM 1 → panelTest out 1: Source disabled"' in html
    assert '"source_id": "cam1"' not in html  # no button posts it


def test_a_disabled_pulled_source_is_not_pulled_but_keeps_its_path(setup):
    pulled = {
        "id": "cam6",
        "label": "CAM 6",
        "media": {
            "path": "media_server",
            "media_instance_id": "mtx",
            "stream_id": "cam6",
            "pull_url": PULL,
        },
    }
    assert setup.post("/api/sources", json=pulled).status_code == 201
    assert config(setup, "mtx-pc", "mtx")["pulled_paths"] == [{"path": "cam6", "url": PULL}]

    set_enabled(setup, "cam6", False)
    assert config(setup, "mtx-pc", "mtx")["pulled_paths"] == []

    # The path stays reserved: another source cannot pull it from elsewhere.
    other = {**pulled, "id": "cam7", "label": "CAM 7"}
    other["media"] = {**pulled["media"], "pull_url": "srt://192.168.105.57:2020"}
    assert setup.post("/api/sources", json=other).status_code == 409


def test_a_disabled_pattern_is_stopped_and_not_published(setup):
    pattern = {
        "id": "src-bars1",
        "label": "BARS 1",
        "media": {"path": "media_server", "media_instance_id": "mtx", "stream_id": "bars1"},
        "generator": {"instance_id": "gen"},
    }
    assert setup.post("/api/sources", json=pattern).status_code == 201
    set_enabled(setup, "src-bars1", False)

    assert config(setup, "mtx-pc", "gen")["patterns"] == []
    assert config(setup, "mtx-pc", "mtx").get("published_paths", []) == []


# --- web forms ---------------------------------------------------------------


def test_the_source_form_has_the_enabled_box(setup):
    assert 'name="enabled" value="true" checked' in setup.get("/sources/new").text
    form = {
        "label": "CAM 1",
        "path": "direct",
        "srt_url": "srt://m",
        "latency_ms": "20",
        "driver": "none",
        "options": "{}",
    }  # box unticked: not sent
    response = setup.post("/sources/cam1", data=form, follow_redirects=False)
    assert response.status_code == 303, response.text
    assert setup.get("/api/sources/cam1").json()["enabled"] is False
    assert 'name="enabled" value="true" >' in setup.get("/sources/cam1").text


# --- web pages (greyed out, switch) -----------------------------------------------


def test_the_sources_page_switches_a_source_at_once(setup):
    setup.put("/api/instances/panelTest/outputs/1/selection", json={"source_id": "cam1"})
    html = setup.get("/sources").text
    assert 'hx-post="/sources/cam1/enabled"' in html
    # Disabling asks first, and says where it is shown.
    assert "Shown on Cadreur 1 output 1: NO SIGNAL there." in html

    response = setup.post("/sources/cam1/enabled")  # switch off: the box is not sent
    assert (response.status_code, response.headers["hx-refresh"]) == (204, "true")
    assert setup.get("/api/sources/cam1").json()["enabled"] is False

    html = setup.get("/sources").text
    row = html[html.index('href="/sources/cam1"') :].split("</tr>")[0]
    assert "Disabled</span>" in row and "Disable CAM 1?" not in row  # enabling asks nothing
    assert '<tr class="os-table__row--disabled">' in html

    setup.post("/sources/cam1/enabled", data={"enabled": "true"})
    assert setup.get("/api/sources/cam1").json()["enabled"] is True


def test_the_disable_message_names_the_path_removed(setup):
    pulled = {
        "id": "cam6",
        "label": "CAM 6",
        "media": {
            "path": "media_server",
            "media_instance_id": "mtx",
            "stream_id": "cam6",
            "pull_url": PULL,
        },
    }
    setup.post("/api/sources", json=pulled)
    assert "Path cam6 is removed from MediaMTX." in setup.get("/sources").text


def test_routing_greys_a_disabled_source(setup):
    assert "Source disabled</li>" not in setup.get("/routing/grid").text  # legend: only if any
    set_enabled(setup, "cam2", False)
    html = setup.get("/routing/grid").text
    assert '<tr class="os-routing__row--disabled">' in html
    assert "Source disabled</li>" in html
    assert "os-route--disabled" in html


def test_other_pages_grey_a_disabled_source(setup):
    set_enabled(setup, "cam2", False)
    rights = setup.get("/instances/panelTest").text
    assert "os-table__row--disabled" in rights and "Disabled</span>" in rights
    tally = setup.get("/tally/table").text
    assert "os-table__row--disabled" in tally
    assert '"source_id": "cam2", "tally"' not in tally  # no tally buttons
    assert '"source_id": "cam1", "tally"' in tally


def test_a_disabled_pattern_shows_as_disabled(setup):
    pattern = {
        "id": "src-bars1",
        "label": "BARS 1",
        "media": {"path": "media_server", "media_instance_id": "mtx", "stream_id": "bars1"},
        "generator": {"instance_id": "gen"},
    }
    setup.post("/api/sources", json=pattern)
    set_enabled(setup, "src-bars1", False)
    html = setup.get("/osmirabars/gen/patterns").text
    assert "os-table__row--disabled" in html
    assert "the pattern is stopped" in html
