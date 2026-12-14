"""Web interface of test patterns (ADR 0029): an osmirabars instance is added
from a node, its page lists its patterns, each one edited in its own form;
the Nodes and Sources pages show them."""

import pytest
from test_osmirabars import listening, published, set_host, status

CATALOG = {
    "osmirabars": {
        "ffmpeg": "9.0.2",
        "error": None,
        "encoders": {"hevc": ["hevc_qsv", "libx265"], "h264": ["libx264"]},
    }
}


@pytest.fixture
def bars(client):
    """The MediaMTX PC: a media server read by its agent, and an osmirabars instance."""
    client.post("/api/nodes", json={"id": "mtx-pc", "label": "PC MediaMTX", "max_decoders": 0})
    client.post(
        "/api/instances",
        json={"id": "mtx", "label": "MediaMTX", "module": "mediamtx", "node_id": "mtx-pc",
              "settings": {"srt_address": "192.168.104.253:8890"}},
    )  # fmt: skip
    client.post(
        "/api/instances",
        json={"id": "gen", "label": "Bars", "module": "osmirabars", "node_id": "mtx-pc"},
    )
    return client


def pattern_form(**fields) -> dict:
    base = {
        "label": "BARS 1",
        "enabled": "true",
        "background": "moving",
        "text": "true",
        "codec": "hevc",
        "encoder": "auto",
        "width": "1920",
        "height": "1080",
        "fps": "50",
        "bitrate_kbps": "8000",
        "output": "publish",
        "media_instance_id": "mtx",
        "stream_id": "bars1",
        "port": "",
        "latency_ms": "20",
    }
    return {**base, **fields}


def generated(client) -> list[dict]:
    return [s for s in client.get("/api/sources").json() if s["generator"]]


# --- the instance ----------------------------------------------------------------


def test_add_an_osmirabars_instance_from_a_node(client):
    client.post("/api/nodes", json={"id": "pc", "label": "PC", "max_decoders": 0})
    html = client.get("/instances/new?node_id=pc").text
    assert '<option value="osmirabars"' in html and 'name="host"' in html

    response = client.post(
        "/instances/new",
        data={"label": "Bars", "node_id": "pc", "module": "osmirabars", "outputs": "1",
              "host": "10.0.0.20", "enabled": "true", "gamepad_output": "1"},
        follow_redirects=False,
    )  # fmt: skip
    assert response.status_code == 303
    instance_id = response.headers["location"].rsplit("/", 1)[1]
    assert response.headers["location"] == f"/osmirabars/{instance_id}"
    created = client.get(f"/api/instances/{instance_id}").json()
    assert (created["outputs"], created["settings"]) == (0, {"host": "10.0.0.20"})
    # The generic page leads to its own.
    again = client.get(f"/instances/{instance_id}", follow_redirects=False)
    assert again.headers["location"] == f"/osmirabars/{instance_id}"


def test_the_instance_page_shows_ffmpeg_and_saves_the_host(bars):
    html = bars.get("/osmirabars/gen").text
    assert "Not reported yet" in html and "No test pattern yet" in html

    status(bars, [], catalog=CATALOG)
    html = bars.get("/osmirabars/gen").text
    assert "9.0.2" in html and "hevc_qsv, libx265" in html

    response = bars.post(
        "/osmirabars/gen",
        data={"label": "Bars", "node_id": "mtx-pc", "host": "bars.lan", "enabled": "true"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert bars.get("/api/instances/gen").json()["settings"] == {"host": "bars.lan"}


def test_the_instance_goes_only_without_patterns(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    refused = bars.post("/osmirabars/gen/delete")
    assert refused.status_code == 422 and "delete them first" in refused.text
    bars.delete("/api/sources/src-a")
    assert bars.post("/osmirabars/gen/delete", follow_redirects=False).status_code == 303


# --- a pattern ---------------------------------------------------------------------


def test_add_a_published_pattern(bars):
    status(bars, [], catalog=CATALOG)
    html = bars.get("/osmirabars/gen/patterns/new").text
    assert 'value="hevc_qsv"' in html and 'name="text" value="true" checked' in html

    response = bars.post(
        "/osmirabars/gen/patterns/new",
        data=pattern_form(flash="true", encoder="hevc_qsv"),
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    [source] = generated(bars)
    assert source["label"] == "BARS 1"
    assert source["media"]["stream_id"] == "bars1"
    generator = source["generator"]
    assert (generator["flash"], generator["beep"], generator["encoder"]) == (
        True, False, "hevc_qsv",
    )  # fmt: skip

    table = bars.get("/osmirabars/gen/patterns").text
    assert "MediaMTX / bars1" in table and "Not reported" in table


def test_a_listener_pattern_and_its_errors(bars):
    form = pattern_form(output="listener", port="9101", media_instance_id="", stream_id="")
    refused = bars.post("/osmirabars/gen/patterns/new", data=form)
    assert refused.status_code == 422 and "has no host" in refused.text

    set_host(bars, "10.7.1.20")
    assert bars.post("/osmirabars/gen/patterns/new", data=form).status_code == 200
    [source] = generated(bars)
    assert source["media"]["srt_url"] == "srt://10.7.1.20:9101?mode=caller"
    assert "Listener :9101" in bars.get("/osmirabars/gen/patterns").text


def test_edit_a_pattern(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    html = bars.get("/osmirabars/gen/patterns/src-a").text
    assert 'value="bars1"' in html and "Delete test pattern" in html

    response = bars.post(
        "/osmirabars/gen/patterns/src-a",
        data=pattern_form(label="BARS A", background="bars", fps="25"),
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    source = bars.get("/api/sources/src-a").json()
    assert source["label"] == "BARS A"
    assert (source["generator"]["background"], source["generator"]["fps"]) == ("bars", 25)


def test_delete_a_pattern(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    html = bars.get("/osmirabars/gen").text
    assert "Path bars1 is removed from MediaMTX" in html  # the confirmation says it
    response = bars.post("/osmirabars/gen/patterns/src-a/delete", follow_redirects=False)
    assert response.status_code == 303
    assert generated(bars) == []


def test_a_pattern_opened_from_routing_goes_back_there(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    response = bars.get("/sources/src-a?next=/routing", follow_redirects=False)
    assert response.headers["location"] == "/osmirabars/gen/patterns/src-a?next=/routing"
    html = bars.get("/osmirabars/gen/patterns/src-a?next=/routing").text
    assert 'href="/routing">← Routing</a>' in html
    assert 'action="/osmirabars/gen/patterns/src-a/delete?next=/routing"' in html

    url = "/osmirabars/gen/patterns/src-a?next=/routing"
    response = bars.post(url, data=pattern_form(), follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/routing")
    # Without it, back to the instance page as before.
    html = bars.get("/osmirabars/gen/patterns/src-a").text
    assert 'href="/osmirabars/gen">← Bars</a>' in html


def test_a_pattern_of_another_instance_is_not_found(bars):
    bars.post(
        "/api/instances",
        json={"id": "gen2", "label": "Bars 2", "module": "osmirabars", "node_id": "mtx-pc"},
    )
    bars.post("/api/sources", json=published("src-a", "bars1"))
    assert bars.get("/osmirabars/gen2/patterns/src-a").status_code == 404


def test_states_in_the_table(bars):
    set_host(bars, "10.7.1.20")
    bars.post("/api/sources", json=published("src-a", "bars1"))
    bars.post("/api/sources", json=listening("src-l", 9101))
    status(bars, [{"id": "gen", "module": "osmirabars", "state": "running", "status": {
        "ffmpeg": "9.0.2", "patterns": {
            "src-a": {"state": "failed", "last_error": "Unknown encoder 'hevc_qsv'"},
            "src-l": {"state": "listening"}}}}])  # fmt: skip

    table = bars.get("/osmirabars/gen/patterns").text
    assert "Failed" in table and "Unknown encoder" in table and "Listening" in table


# --- the other pages -----------------------------------------------------------------


def test_the_node_card(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    status(bars, [{"id": "gen", "module": "osmirabars", "state": "running", "status": {
        "ffmpeg": "9.0.2", "patterns": {"src-a": {"state": "running"}}}}])  # fmt: skip

    html = bars.get("/nodes/groups").text
    card = html.split('aria-label="Instance Bars"')[1].split("</a>")[0]
    assert 'href="/osmirabars/gen"' in html
    assert "Patterns" in card and "9.0.2" in card and "Running" in card
    assert "Decoding" not in card


def test_the_sources_page_marks_test_patterns(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))

    html = bars.get("/sources").text
    assert "Test pattern" in html and "generated by Bars" in html
    edit = bars.get("/sources/src-a", follow_redirects=False)
    assert edit.status_code == 303
    assert edit.headers["location"] == "/osmirabars/gen/patterns/src-a"
