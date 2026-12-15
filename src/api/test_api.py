from fastapi.testclient import TestClient
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from main import app, ORIGINS

client = TestClient(app)


def test_stream_matches_http():
    with client.websocket_connect("/stream", headers={"origin": ORIGINS[0]}) as ws:
        for data in (bytes(4320), bytes(range(240))*18):
            ws.send_bytes(data)
            result = ws.receive_json()
            http = client.post("/predict", content=data).json()
            assert result["vector"] == http["vector"]
            assert result["inference_ms"] >= 0 and http["inference_ms"] >= 0
        ws.send_bytes(b"bad")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008


def test_stream_rejects_unknown_origin():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/stream", headers={"origin": "https://example.org"}):
            pytest.fail("unexpected connection")


def test_api_contract():
    assert client.get("/health").json()["frame_bytes"] == 4320
    assert set(client.get("/openapi.json").json()["paths"]) == {"/predict", "/health", "/calibrate"}


def test_prediction():
    result = client.post("/predict", content=bytes(4320))
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert np.isclose(np.linalg.norm(result.json()["vector"]), 1)
    assert client.post("/predict", content=b"bad").status_code == 422
    assert client.post("/predict", content=bytes(12001)).status_code == 413


@pytest.mark.parametrize("count", [5, 9])
def test_calibration(count):
    grid = [dict(x=x, y=y, features=[x/5, y/5, x/10, y/10])
            for x in (.08, .5, .92) for y in (.08, .5, .92)]
    if count == 5:
        grid = grid[::2]
    r = client.post("/calibrate", json=grid)
    assert r.status_code == 200
    assert r.json()["point_count"] == count
    assert r.json()["loo_error"] < .15
    assert client.post("/calibrate", json=grid[:-1]).status_code == 422
    assert client.post("/calibrate", json=grid[:1]*count).status_code == 422
    for p in grid:
        p["features"] = [0]*4
    assert client.post("/calibrate", json=grid).status_code == 422
