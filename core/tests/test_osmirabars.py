"""Test patterns (ADR 0029): an osmirabars instance makes generated sources,
published to a media server (the agent of the MediaMTX machine keeps their
path) or listening in SRT on its node."""

import pytest
from conftest import add_mediamtx, instance_config

SRT = "192.168.104.253:8890"


@pytest.fixture
def bars(client):
    """The MediaMTX PC: a media server read by its agent, and an osmirabars instance."""
    client.post("/api/nodes", json={"id": "mtx-pc", "label": "PC MediaMTX", "max_decoders": 0})
    for body in (
        {"id": "mtx", "label": "MediaMTX", "module": "mediamtx", "settings": {"srt_address": SRT}},
        {"id": "gen", "label": "Bars", "module": "osmirabars", "settings": {}},
    ):
        response = client.post("/api/instances", json={**body, "node_id": "mtx-pc"})
        assert response.status_code == 201, response.text
    return client


def published(source_id: str, path: str, **generator) -> dict:
    return {
        "id": source_id,
        "label": source_id.upper(),
        "media": {"path": "media_server", "media_instance_id": "mtx", "stream_id": path},
        "generator": {"instance_id": "gen", **generator},
    }


def listening(source_id: str, port: int, **generator) -> dict:
    return {
        "id": source_id,
        "label": source_id.upper(),
        "media": {"path": "direct", "port": port},
        "generator": {"instance_id": "gen", **generator},
    }


def body(source: dict) -> dict:
    """A PUT body: the id is in the route."""
    return {k: v for k, v in source.items() if k != "id"}


def set_host(client, host: str | None) -> None:
    response = client.put(
        "/api/instances/gen",
        json={"label": "Bars", "module": "osmirabars", "node_id": "mtx-pc",
              "settings": {"host": host}},
    )  # fmt: skip
    assert response.status_code == 200, response.text


def node_config(client, instance_id: str) -> dict:
    return instance_config(client.get("/api/nodes/mtx-pc/config").json(), instance_id)


def status(client, instances: list[dict], catalog: dict | None = None) -> None:
    data = {"agent_version": "0.1.0", "instances": instances}
    if catalog is not None:
        data["catalog"] = catalog
    response = client.post("/api/nodes/mtx-pc/status", json=data)
    assert response.status_code in (200, 204), response.text


# --- the instance ----------------------------------------------------------------


def test_an_osmirabars_instance_runs_on_a_node_without_outputs(client):
    client.post("/api/nodes", json={"id": "pc", "label": "PC", "max_decoders": 0})
    alone = {"label": "Bars", "module": "osmirabars", "settings": {}}
    assert client.post("/api/instances", json=alone).status_code == 422
    with_outputs = {**alone, "node_id": "pc", "outputs": 1}
    assert client.post("/api/instances", json=with_outputs).status_code == 422
    bad_host = {**alone, "node_id": "pc", "settings": {"host": "not a host"}}
    assert client.post("/api/instances", json=bad_host).status_code == 422

    created = client.post("/api/instances", json={**alone, "node_id": "pc"}).json()
    assert (created["module"], created["outputs"], created["settings"]) == (
        "osmirabars", 0, {"host": None},
    )  # fmt: skip


def test_no_rights_for_an_osmirabars_instance(bars):
    bars.post("/api/sources", json=published("src-bars1", "bars1"))
    right = {"position": 1, "decode": True, "view": True, "control": False}
    assert bars.put("/api/instances/gen/rights/src-bars1", json=right).status_code == 409


# --- a published pattern -----------------------------------------------------------


def test_a_published_pattern_is_read_through_its_media_server(bars):
    response = bars.post("/api/sources", json=published("src-bars1", "bars1", codec="h264"))
    assert response.status_code == 201, response.text
    source = response.json()

    assert source["media"]["srt_url"] == f"srt://{SRT}?mode=caller&streamid=read:bars1"
    assert source["media"]["codec"] == "h264"  # the readers know what comes
    generator = source["generator"]
    assert generator["instance_id"] == "gen"
    assert (generator["width"], generator["fps"], generator["encoder"]) == (1920, 50, "auto")
    assert generator["runtime"] is None  # nothing reported yet


def test_the_node_gets_the_patterns_and_the_published_paths(bars):
    before = node_config(bars, "mtx")["version"]
    bars.post("/api/sources", json=published("src-bars1", "bars1", flash=True))

    mtx = node_config(bars, "mtx")
    assert mtx["published_paths"] == [{"path": "bars1"}]
    assert mtx["version"] != before
    gen = node_config(bars, "gen")
    assert gen["instance"] == {"id": "gen", "label": "Bars", "outputs": 0}
    [pattern] = gen["patterns"]
    assert pattern["id"] == "src-bars1" and pattern["label"] == "SRC-BARS1"
    assert pattern["flash"] is True and pattern["codec"] == "hevc"
    assert pattern["output"] == {
        "mode": "publish",
        "host": "192.168.104.253",
        "port": 8890,
        "stream_id": "bars1",
        "latency_ms": 20,
    }
    assert "instance_id" not in pattern


def test_a_media_server_without_patterns_keeps_its_configuration_version(bars):
    """Deploying this Core changes nothing for the agents of today."""
    mtx = node_config(bars, "mtx")
    assert mtx["published_paths"] == []
    bars.post("/api/sources", json=published("src-bars1", "bars1"))
    bars.delete("/api/sources/src-bars1")
    assert node_config(bars, "mtx")["version"] == mtx["version"]


def test_one_sender_per_path(bars):
    assert bars.post("/api/sources", json=published("src-a", "bars1")).status_code == 201
    second = bars.post("/api/sources", json=published("src-b", "bars1"))
    assert second.status_code == 409
    assert "already kept by Osmira" in second.json()["detail"]

    pulled = {
        "id": "src-p",
        "label": "PULLED",
        "media": {
            "path": "media_server",
            "media_instance_id": "mtx",
            "stream_id": "bars1",
            "pull_url": "srt://10.0.0.1:2000",
        },
    }
    refused = bars.post("/api/sources", json=pulled)
    assert refused.status_code == 409
    assert "published by a test pattern" in refused.json()["detail"]


def test_a_path_of_the_mediamtx_configuration_is_refused(bars):
    status(
        bars,
        [{"id": "mtx", "module": "mediamtx", "state": "running", "status": {
            "mediamtx": {"reachable": True, "paths": [], "config": {}},
            "pulled_paths": {}, "configured_paths": ["cam1"]}}],
    )  # fmt: skip
    response = bars.post("/api/sources", json=published("src-a", "cam1"))
    assert response.status_code == 409
    assert "MediaMTX configuration" in response.json()["detail"]


def test_publishing_needs_a_media_server_read_by_an_agent(bars):
    add_mediamtx(bars, "direct-mtx", "Direct", "http://10.0.0.9:9997")
    source = published("src-a", "bars1")
    source["media"]["media_instance_id"] = "direct-mtx"
    response = bars.post("/api/sources", json=source)
    assert response.status_code == 409
    assert "through the agent" in response.json()["detail"]


def test_the_published_path_state_comes_from_the_agent(bars):
    bars.post("/api/sources", json=published("src-bars1", "bars1"))
    status(
        bars,
        [{"id": "mtx", "module": "mediamtx", "state": "running", "status": {
            "mediamtx": {"reachable": True, "paths": [], "config": {}},
            "pulled_paths": {}, "configured_paths": ["bars1"],
            "published_paths": {"bars1": {"state": "added", "error": None, "readded": 0}}}}],
    )  # fmt: skip
    pulled = bars.get("/api/instances/mtx/mediamtx/paths").json()["pulled"]
    assert pulled == [
        {
            "path": "bars1",
            "url": "publisher",
            "sources": ["src-bars1"],
            "state": "added",
            "error": None,
            "readded": 0,
            "last_readded": None,
        }
    ]


# --- a listener pattern ----------------------------------------------------------------


def test_a_listener_pattern_is_called_at_its_instance_host(bars):
    refused = bars.post("/api/sources", json=listening("src-l1", 9101))
    assert refused.status_code == 409
    assert "has no host" in refused.json()["detail"]

    set_host(bars, "10.7.1.20")
    source = bars.post("/api/sources", json=listening("src-l1", 9101)).json()
    assert source["media"]["srt_url"] == "srt://10.7.1.20:9101?mode=caller"
    assert node_config(bars, "gen")["patterns"][0]["output"] == {
        "mode": "listener",
        "port": 9101,
        "host": None,
        "stream_id": None,
        "latency_ms": 20,
    }

    set_host(bars, "bars.lan")  # the readers follow
    assert bars.get("/api/sources/src-l1").json()["media"]["srt_url"] == (
        "srt://bars.lan:9101?mode=caller"
    )
    put = bars.put(
        "/api/instances/gen",
        json={"label": "Bars", "module": "osmirabars", "node_id": "mtx-pc", "settings": {}},
    )
    assert put.status_code == 409 and "needs a host" in put.json()["detail"]


def test_a_port_once_per_node(bars):
    set_host(bars, "10.7.1.20")
    assert bars.post("/api/sources", json=listening("src-l1", 9101)).status_code == 201
    taken = bars.post("/api/sources", json=listening("src-l2", 9101))
    assert taken.status_code == 409 and "port 9101" in taken.json()["detail"]
    # The pattern itself may keep its port when it changes.
    again = bars.put("/api/sources/src-l1", json=body(listening("src-l1", 9101, fps=25)))
    assert again.status_code == 200, again.text


def test_a_listener_pattern_gives_neither_host_nor_listener_mode(bars):
    set_host(bars, "10.7.1.20")
    with_host = listening("src-l1", 9101)
    with_host["media"]["host"] = "10.0.0.1"
    assert bars.post("/api/sources", json=with_host).status_code == 422
    as_listener = listening("src-l1", 9101)
    as_listener["media"]["mode"] = "listener"
    assert bars.post("/api/sources", json=as_listener).status_code == 422


# --- encoders, control, update, delete ---------------------------------------------------


def test_a_named_encoder_must_work_on_the_node(bars):
    refused = bars.post("/api/sources", json=published("src-a", "bars1", encoder="hevc_qsv"))
    assert refused.status_code == 409 and "none reported" in refused.json()["detail"]

    status(bars, [], catalog={"osmirabars": {
        "ffmpeg": "9.0.2", "error": None,
        "encoders": {"hevc": ["hevc_qsv", "libx265"], "h264": ["libx264"]}}})  # fmt: skip
    ok = bars.post("/api/sources", json=published("src-a", "bars1", encoder="hevc_qsv"))
    assert ok.status_code == 201, ok.text
    wrong_codec = published("src-b", "bars2", codec="h264", encoder="hevc_qsv")
    assert bars.post("/api/sources", json=wrong_codec).status_code == 409


def test_a_pattern_cannot_be_driven_nor_pulled(bars):
    driven = published("src-a", "bars1")
    driven["control"] = {"driver": "panasonic_aw"}
    assert bars.post("/api/sources", json=driven).status_code == 422
    pulled = published("src-a", "bars1")
    pulled["media"]["pull_url"] = "srt://10.0.0.1:2000"
    assert bars.post("/api/sources", json=pulled).status_code == 422
    odd = published("src-a", "bars1", width=1919)
    assert bars.post("/api/sources", json=odd).status_code == 422


def test_an_update_must_keep_or_drop_the_generator_explicitly(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    plain = body(published("src-a", "bars1"))
    del plain["generator"]

    refused = bars.put("/api/sources/src-a", json=plain)
    assert refused.status_code == 409
    assert "test pattern of" in refused.json()["detail"]

    dropped = bars.put("/api/sources/src-a", json={**plain, "generator": None})
    assert dropped.status_code == 200 and dropped.json()["generator"] is None
    assert node_config(bars, "gen")["patterns"] == []
    assert node_config(bars, "mtx")["published_paths"] == []


def test_the_instance_goes_only_without_patterns(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    refused = bars.delete("/api/instances/gen")
    assert refused.status_code == 409 and "SRC-A" in refused.json()["detail"]
    assert bars.delete("/api/sources/src-a").status_code == 204
    assert bars.delete("/api/instances/gen").status_code == 204


def test_what_the_instance_reports_of_each_pattern(bars):
    bars.post("/api/sources", json=published("src-a", "bars1"))
    status(bars, [{"id": "gen", "module": "osmirabars", "state": "running", "status": {
        "ffmpeg": "9.0.2", "patterns": {"src-a": {
            "state": "running", "encoder": "hevc_qsv", "fps": 50.0, "frames": 900,
            "starts": 1, "last_error": None}}}}])  # fmt: skip

    runtime = bars.get("/api/sources/src-a").json()["generator"]["runtime"]
    assert runtime["state"] == "running" and runtime["encoder"] == "hevc_qsv"
    assert runtime["fps"] == 50.0 and runtime["starts"] == 1
    listed = next(s for s in bars.get("/api/sources").json() if s["id"] == "src-a")
    assert listed["generator"]["runtime"]["state"] == "running"


def test_the_web_pages_still_show_with_patterns(bars):
    """Until the web interface knows the module (step 4b), its pages work."""
    set_host(bars, "10.7.1.20")
    bars.post("/api/sources", json=published("src-a", "bars1"))
    bars.post("/api/sources", json=listening("src-l", 9101))
    for page in ("/", "/sources", "/nodes", "/media-servers/mtx", "/tally", "/links"):
        response = bars.get(page)
        assert response.status_code == 200, (page, response.text[:500])
