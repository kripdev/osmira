"""Duplicate a source from the Sources page: the "Add source" form prefilled
with its settings and a free label; on save, its camera password (unless one
is typed or "no password" is ticked) and its rights are copied too."""

import html
import re

import pytest
from conftest import add_node_instance, instance_config
from test_pulled_sources import mtx  # noqa: F401  (fixture)
from test_pulled_sources import source as pulled_source
from test_web_admin import SOURCE_FORM
from test_web_osmirabars import bars, published  # noqa: F401  (fixture)


@pytest.fixture
def setup(client):
    """CAM 1 (camera with a password) on two instances: position 1 on panelTest,
    no position on panel2 (ADR 0031); panelTest already has a source at 3."""
    add_node_instance(client, {"id": "panelTest", "label": "Cadreur 1"})
    add_node_instance(client, {"id": "panel2", "label": "Cadreur 2"})
    client.post("/sources/new", data=SOURCE_FORM)
    client.post(
        "/api/sources", json={"id": "cam3", "label": "CAM 3", "media": {"srt_url": "srt://m"}}
    )
    right(client, "panelTest", "cam1", 1, control=True)
    right(client, "panelTest", "cam3", 3)
    right(client, "panel2", "cam1", None, control=True)
    return client


def right(client, instance_id: str, source_id: str, position: int | None, control: bool = False):
    response = client.put(
        f"/api/instances/{instance_id}/rights/{source_id}",
        json={"position": position, "decode": True, "view": True, "control": control},
    )
    assert response.status_code == 200, response.text


def copy_form(client, source_id: str) -> dict:
    """What the browser sends back from the prefilled form, untouched."""
    page = client.get(f"/sources/new?copy_of={source_id}").text
    form = {
        name: value
        for name, value in re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', page)
        if name not in ("enabled", "controllable", "pulled", "clear_password")
    }
    checked = re.findall(r'<input type="checkbox" name="([^"]+)" value="true" checked', page)
    form.update({name: "true" for name in checked})
    for name, value in re.findall(
        r'<select id="[^"]+" name="([^"]+)".*?<option value="([^"]*)"[^>]*selected', page, re.S
    ):
        form[name] = value
    return {name: html.unescape(value) for name, value in form.items()}


def by_label(client, label: str) -> dict:
    [found] = [s for s in client.get("/api/sources").json() if s["label"] == label]
    return found


def password_on(client, instance_id: str, source_id: str) -> str | None:
    """The camera password as the instance receives it (served in clear, no auth yet)."""
    config = instance_config(client.get(f"/api/nodes/{instance_id}/config").json(), instance_id)
    [found] = [s for s in config["sources"] if s["id"] == source_id]
    return found["control"]["password"]


def test_the_sources_page_offers_duplicate(setup):
    page = setup.get("/sources").text
    assert 'href="/sources/new?copy_of=cam1"' in page


def test_the_form_is_prefilled_with_a_free_label_and_no_id(setup):
    page = setup.get("/sources/new?copy_of=cam1").text

    assert 'value="CAM 1 (copy)"' in page
    assert 'name="copy_of" value="cam1"' in page
    assert 'value="192.168.105.51"' in page and 'value="admin"' in page
    assert "readonly" not in page.split('id="label"')[0]  # no id field: generated
    assert "Copied from CAM 1. Empty: copied." in page
    assert "secret" not in page  # the password is never shown


def test_save_copies_settings_password_and_rights(setup):
    response = setup.post("/sources/new", data=copy_form(setup, "cam1"), follow_redirects=False)
    assert response.status_code == 303, response.text

    copy = by_label(setup, "CAM 1 (copy)")
    assert copy["id"].startswith("src-")
    assert copy["control"]["driver"] == "panasonic_aw"
    assert copy["control"]["host"] == "192.168.105.51"
    assert copy["media"]["srt_url"] == by_label(setup, "CAM 1")["media"]["srt_url"]
    assert password_on(setup, "panelTest", copy["id"]) == "secret"
    rights = {
        instance: {r["source_id"]: r for r in setup.get(f"/api/instances/{instance}/rights").json()}
        for instance in ("panelTest", "panel2")
    }
    assert rights["panelTest"][copy["id"]]["position"] == 4  # after the last one (3)
    assert rights["panelTest"][copy["id"]]["control"] is True
    assert rights["panel2"][copy["id"]]["position"] is None  # none stays none


def test_a_second_copy_gets_the_next_label(setup):
    setup.post("/sources/new", data=copy_form(setup, "cam1"))

    assert 'value="CAM 1 (copy 2)"' in setup.get("/sources/new?copy_of=cam1").text


def test_a_typed_password_replaces_the_copied_one(setup):
    setup.post("/sources/new", data={**copy_form(setup, "cam1"), "password": "other"})

    assert password_on(setup, "panelTest", by_label(setup, "CAM 1 (copy)")["id"]) == "other"


def test_no_password_can_be_chosen(setup):
    setup.post("/sources/new", data={**copy_form(setup, "cam1"), "clear_password": "on"})

    copy = by_label(setup, "CAM 1 (copy)")
    assert copy["control"]["password_set"] is False


def test_a_pulled_source_gets_a_free_path(mtx):  # noqa: F811
    url = "rtsp://192.168.105.57/stream"
    mtx.post("/api/sources", json=pulled_source("fr7", "fr7", url))
    mtx.post("/api/sources", json=pulled_source("fr7b", "fr7-copy", "rtsp://192.168.105.58/s"))

    page = mtx.get("/sources/new?copy_of=fr7").text

    assert 'value="fr7-copy-2"' in page  # fr7-copy is taken
    assert f'value="{url}"' in page


def test_a_test_pattern_cannot_be_duplicated(bars):  # noqa: F811
    bars.post("/api/sources", json=published("src-a", "bars1"))

    assert "copy_of=src-a" not in bars.get("/sources").text
    assert bars.get("/sources/new?copy_of=src-a").status_code == 404


def test_a_long_label_is_cut_to_stay_within_64_characters(setup):
    setup.post(
        "/api/sources", json={"id": "long", "label": "L" * 64, "media": {"srt_url": "srt://m"}}
    )

    page = setup.get("/sources/new?copy_of=long").text

    assert f'value="{"L" * 57} (copy)"' in page
