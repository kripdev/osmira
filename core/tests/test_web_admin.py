"""Admin pages: sources, instances, rights. Same rules as the REST API."""

import pytest

SOURCE_FORM = {
    "id": "cam1",
    "label": "CAM 1",
    "enabled": "true",
    "path": "direct",  # with an imposed URL below
    "srt_url": "srt://192.168.104.253:8890?mode=caller&streamid=read:cam1",
    "latency_ms": "20",
    "codec": "hevc",
    "controllable": "true",
    "driver": "panasonic_aw",
    "host": "192.168.105.51",
    "port": "80",
    "username": "admin",
    "password": "secret",
    "options": "{}",
}


def source(client, source_id: str = "cam1") -> dict:
    return client.get(f"/api/sources/{source_id}").json()


# --- sources ------------------------------------------------------------------


def test_create_source_from_the_form(client):
    response = client.post("/sources/new", data=SOURCE_FORM, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/sources"
    created = source(client)
    assert created["media"]["latency_ms"] == 20
    assert created["control"]["port"] == 80
    assert created["control"]["password_set"] is True
    page = client.get("/sources").text
    assert "CAM 1" in page and "secret" not in page


def test_the_form_creates_a_source_with_a_generated_id(client):
    form = {k: v for k, v in SOURCE_FORM.items() if k != "id"}  # the page has no id field

    client.post("/sources/new", data=form)

    [created] = client.get("/api/sources").json()
    assert created["id"].startswith("src-")
    page = client.get(f"/sources/{created['id']}").text
    assert f'value="{created["id"]}" readonly' in page
    assert 'data-copy="id"' in page


def test_the_form_refuses_a_label_already_used(client):
    client.post("/sources/new", data=SOURCE_FORM)
    form = {**SOURCE_FORM, "id": "", "label": "cam 1"}

    page = client.post("/sources/new", data=form).text

    assert "already used" in page
    assert len(client.get("/api/sources").json()) == 1


def test_unchecked_controllable_saves_no_driver(client):
    form = {k: v for k, v in SOURCE_FORM.items() if k != "controllable"}  # unchecked box

    client.post("/sources/new", data=form)

    assert source(client)["control"]["driver"] == "none"
    page = client.get("/sources/cam1").text
    assert 'name="controllable" value="true" >' in page  # shown unchecked


def test_controllable_source_shows_checked(client):
    client.post("/sources/new", data=SOURCE_FORM)

    assert 'name="controllable" value="true" checked' in client.get("/sources/cam1").text


def test_invalid_source_form_shows_errors_and_keeps_input(client):
    bad = {**SOURCE_FORM, "id": "cam 1", "srt_url": "rtsp://x", "opt_min_interval_ms": "fast"}

    response = client.post("/sources/new", data=bad)

    assert response.status_code == 422
    assert "is not a valid int" in response.text
    assert 'value="CAM 1"' in response.text  # what was typed is kept
    assert client.get("/api/sources").json() == []


def test_invalid_fields_are_all_reported(client):
    bad = {**SOURCE_FORM, "id": "cam 1", "srt_url": "rtsp://x"}

    response = client.post("/sources/new", data=bad)

    assert response.status_code == 422
    assert "id:" in response.text
    assert "media srt_url:" in response.text


def test_duplicate_source_is_refused(client):
    client.post("/sources/new", data=SOURCE_FORM)

    response = client.post("/sources/new", data=SOURCE_FORM)

    assert response.status_code == 422
    assert "already exists" in response.text


def test_edit_page_never_shows_the_password(client):
    client.post("/sources/new", data=SOURCE_FORM)

    page = client.get("/sources/cam1").text

    assert "secret" not in page
    assert "Stored. Empty: kept." in page
    assert 'value="192.168.105.51"' in page


def test_edit_keeps_password_when_left_empty(client):
    client.post("/sources/new", data=SOURCE_FORM)

    form = {**SOURCE_FORM, "label": "WIDE", "password": ""}
    response = client.post("/sources/cam1", data=form, follow_redirects=False)

    assert response.status_code == 303
    assert source(client)["label"] == "WIDE"
    assert source(client)["control"]["password_set"] is True


def test_edit_can_clear_the_password(client):
    client.post("/sources/new", data=SOURCE_FORM)

    client.post("/sources/cam1", data={**SOURCE_FORM, "password": "", "clear_password": "on"})

    assert source(client)["control"]["password_set"] is False


def test_delete_source(client):
    client.post("/sources/new", data=SOURCE_FORM)

    response = client.post("/sources/cam1/delete", follow_redirects=False)

    assert response.status_code == 303
    assert client.get("/api/sources/cam1").status_code == 404


def test_unknown_source_page_is_404(client):
    assert client.get("/sources/nope").status_code == 404


def test_source_form_opened_from_routing_goes_back_there(client):
    client.post("/sources/new", data=SOURCE_FORM)
    html = client.get("/sources/cam1?next=/routing").text
    assert '<a class="os-btn os-btn--ghost os-btn--sm" href="/routing">← Routing</a>' in html
    assert '<a class="os-btn os-btn--secondary" href="/routing">Cancel</a>' in html
    assert 'action="/sources/cam1/delete?next=/routing"' in html

    response = client.post("/sources/cam1?next=/routing", data=SOURCE_FORM, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/routing")
    response = client.post("/sources/cam1/delete?next=/routing", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/routing")


def test_source_form_ignores_an_unknown_next_page(client):
    """Only known pages: a link must not send the browser anywhere."""
    client.post("/sources/new", data=SOURCE_FORM)
    html = client.get("/sources/cam1?next=https://example.com").text
    assert "example.com" not in html and 'href="/sources">← Sources</a>' in html
    response = client.post(
        "/sources/cam1?next=//example.com", data=SOURCE_FORM, follow_redirects=False
    )
    assert response.headers["location"] == "/sources"


# --- nodes and instances --------------------------------------------------------

NODE = {"id": "panelTest", "label": "Pi 1", "max_decoders": 4, "outputs": 2}
INSTANCE_FORM = {
    "id": "panelTest",
    "label": "Cadreur 1",
    "node_id": "panelTest",
    "module": "osmiracam",
    "outputs": "1",
    "enabled": "true",
}


def add_node(client, **fields) -> None:
    """Nodes come from their agent (ADR 0023): the API stands in for it."""
    assert client.post("/api/nodes", json={**NODE, **fields}).status_code == 201


def test_no_node_is_created_by_hand(client):
    page = client.get("/nodes").text

    assert "/nodes/new" not in page
    assert "start an Osmira agent" in page
    assert client.get("/nodes/new").status_code == 404


def test_add_an_instance_on_a_node(client):
    add_node(client)

    page = client.get("/instances/new?node_id=panelTest").text

    assert '<option value="panelTest" selected>' in page


def test_node_list_shows_capacity(client):
    add_node(client)
    client.post("/instances/new", data=INSTANCE_FORM)

    client.post("/api/nodes/panelTest/status", json={"agent_version": "0.1.0"})

    page = client.get("/nodes").text

    assert "Pi 1" in page and "0 / 4" in page and "1 / 2" in page  # decoders, outputs


def test_node_with_instances_is_not_deleted(client):
    add_node(client)
    client.post("/instances/new", data=INSTANCE_FORM)

    page = client.post("/nodes/panelTest/delete")

    assert page.status_code == 422 and "move or delete them first" in page.text
    assert client.get("/api/nodes/panelTest").status_code == 200


def test_create_instance_then_go_to_its_page(client):
    add_node(client)
    response = client.post("/instances/new", data=INSTANCE_FORM, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/instances/panelTest"
    created = client.get("/api/instances/panelTest").json()
    assert (created["label"], created["node_id"], created["enabled"]) == (
        "Cadreur 1",
        "panelTest",
        True,
    )


def test_edit_instance_and_refuse_bad_values(client):
    add_node(client)
    client.post("/instances/new", data=INSTANCE_FORM)

    ok = client.post("/instances/panelTest", data={**INSTANCE_FORM, "outputs": "2"})
    bad = client.post("/instances/panelTest", data={**INSTANCE_FORM, "outputs": "0"})
    too_many = client.post("/instances/panelTest", data={**INSTANCE_FORM, "outputs": "3"})
    unticked = {k: v for k, v in INSTANCE_FORM.items() if k != "enabled"}
    disabled = client.post("/instances/panelTest", data=unticked)

    assert ok.status_code == 200  # after the redirect
    assert bad.status_code == 422 and "outputs:" in bad.text
    assert (
        too_many.status_code == 422
        and "node “Pi 1” (" in too_many.text
        and "has 2 outputs" in too_many.text
    )
    assert disabled.status_code == 200
    assert client.get("/api/instances/panelTest").json()["enabled"] is False


def test_delete_instance(client):
    add_node(client)
    client.post("/instances/new", data=INSTANCE_FORM)

    client.post("/instances/panelTest/delete")

    assert client.get("/api/instances/panelTest").status_code == 404


# --- sources of an instance (rights) ------------------------------------------


@pytest.fixture
def setup(client):
    add_node(client, max_decoders=1)
    client.post("/instances/new", data=INSTANCE_FORM)
    for n in (1, 2):
        client.post("/sources/new", data={**SOURCE_FORM, "id": f"cam{n}", "label": f"CAM {n}"})
    return client


def save_right(client, source_id: str, **fields):
    return client.post(f"/instances/panelTest/sources/{source_id}", data=fields)


def rights(client) -> list[dict]:
    return client.get("/api/instances/panelTest/rights").json()


def test_instance_page_lists_every_source(setup):
    page = setup.get("/instances/panelTest").text

    assert (
        '<ol class="os-crumbs"><li><a href="/nodes">Nodes</a></li><li>Instances</li></ol>' in page
    )
    assert '<h1 class="os-page-header__title">Cadreur 1</h1>' in page
    assert ">CAM 1</span>" in page and ">CAM 2</span>" in page
    assert "0 with picture" in page
    assert page.count('role="switch"') == 4  # picture and control per source
    assert ">Save<" not in page[page.index('id="sources"') :]  # saved at once


def test_former_rights_page_leads_to_the_instance(setup):
    response = setup.get("/instances/panelTest/rights", follow_redirects=False)

    assert response.headers["location"] == "/instances/panelTest"


def test_picture_sets_decode_and_view(setup):
    response = save_right(setup, "cam1", position="1", picture="true")

    assert response.status_code == 200
    assert 'id="sources"' in response.text and "<html" not in response.text
    assert "os-table__row--saved" in response.text
    assert rights(setup) == [
        {"source_id": "cam1", "position": 1, "decode": True, "view": True, "control": False}
    ]


def test_control_alone_is_kept(setup):
    save_right(setup, "cam1", position="1", control="true")

    assert rights(setup) == [
        {"source_id": "cam1", "position": 1, "decode": False, "view": False, "control": True}
    ]


def test_a_source_switched_on_first_gets_the_next_position(setup):
    save_right(setup, "cam1", picture="true")
    save_right(setup, "cam2", control="true")

    assert [(r["source_id"], r["position"]) for r in rights(setup)] == [("cam1", 10), ("cam2", 20)]


def test_switching_everything_off_keeps_the_position(setup):
    save_right(setup, "cam1", position="7", picture="true", control="true")
    save_right(setup, "cam1", position="7")

    assert rights(setup) == [
        {"source_id": "cam1", "position": 7, "decode": False, "view": False, "control": False}
    ]


def test_refused_change_shows_the_reason_and_the_stored_row(setup):
    save_right(setup, "cam1", position="1", picture="true")

    taken = save_right(setup, "cam2", position="1", control="true")  # position used by cam1

    assert "already used by “CAM 1” (cam1)" in taken.text
    assert len(rights(setup)) == 1


def test_picture_is_never_greyed(setup):
    """ADR 0022: an instance may show any number of sources."""
    save_right(setup, "cam1", position="1", picture="true")

    page = setup.get("/instances/panelTest").text

    assert "1 with picture" in page
    assert "disabled" not in page[page.index('id="sources"') :]


def test_rights_change_reaches_the_instance(setup):
    with setup.stream("GET", "/api/nodes/panelTest/events") as stream:
        lines = stream.iter_lines()
        while next(lines) != "":  # skip the initial state event
            pass

        save_right(setup, "cam1", position="1", picture="true")

        assert next(lines) == "event: config_changed"


def test_source_forms_have_no_placeholder_and_help_behind_a_button(client):
    client.post("/sources/new", data=SOURCE_FORM)

    for url in ("/sources/new", "/sources/cam1", "/sources/new?path=media_server"):
        page = client.get(url).text
        assert "placeholder" not in page, url
        assert 'class="os-info"' in page and 'class="os-popover"' in page and "hidden" in page


def test_source_id_is_read_only_once_created(client):
    client.post("/sources/new", data=SOURCE_FORM)

    page = client.get("/sources/cam1").text

    assert 'class="os-field os-field--readonly"' in page
    assert 'id="id" value="cam1" readonly' in page and 'name="id"' not in page


# --- UMD column of the Sources page ---------------------------------------------


def test_sources_page_shows_the_umd_coloured_after_the_tally(client):
    client.post("/sources/new", data=SOURCE_FORM)
    client.post("/sources/new", data={**SOURCE_FORM, "id": "cam2", "label": "CAM 2"})
    client.post("/api/umd", json={"source_id": "cam1", "text": "PLATEAU LARGE"})
    client.post("/api/tally", json={"source_id": "cam1", "tally": "pgm"})

    page = client.get("/sources").text

    assert (
        '<span id="umd-cam1" class="os-tally-text--program" title="Tally PGM">'
        "PLATEAU LARGE</span>" in page
    )
    # No UMD set: the cell stays empty (the screen shows the label).
    assert '<span id="umd-cam2" title="Tally OFF"></span>' in page
    assert 'hx-get="/sources/umd" hx-trigger="every 2s"' in page


def test_umd_cells_follow_the_tally_out_of_band(client):
    client.post("/sources/new", data=SOURCE_FORM)
    client.post("/api/umd", json={"source_id": "cam1", "text": "CAM 1 PVW"})
    client.post("/api/tally", json={"source_id": "cam1", "tally": "pvw"})

    cells = client.get("/sources/umd").text

    assert (
        '<span id="umd-cam1" class="os-tally-text--preview" title="Tally PVW" '
        'hx-swap-oob="true">CAM 1 PVW</span>' in cells
    )
    assert "<table" not in cells  # the cells only

    client.post("/api/tally", json={"source_id": "cam1", "tally": "off"})
    assert 'class="os-tally-text' not in client.get("/sources/umd").text


def test_instance_form_sets_the_minimum_srt_latency(client):
    add_node(client)
    client.post("/instances/new", data=INSTANCE_FORM)
    page = client.get("/instances/panelTest").text
    assert 'name="min_latency_ms" value=""' in page and "Minimum SRT latency" in page

    client.post("/instances/panelTest", data={**INSTANCE_FORM, "min_latency_ms": "250"})
    assert client.get("/api/instances/panelTest").json()["settings"] == {"min_latency_ms": 250}
    assert 'name="min_latency_ms" value="250"' in client.get("/instances/panelTest").text

    bad = client.post("/instances/panelTest", data={**INSTANCE_FORM, "min_latency_ms": "-5"})
    assert bad.status_code == 422 and "min_latency_ms" in bad.text

    client.post("/instances/panelTest", data={**INSTANCE_FORM, "min_latency_ms": ""})
    assert client.get("/api/instances/panelTest").json()["settings"] == {}
