from __future__ import annotations

import pytest


def test_four_pages_and_external_api_routes(tmp_path):
    pytest.importorskip("flask")
    from backend.app import create_app
    from backend.node_service import Node4Service

    service = Node4Service(data_dir=tmp_path, network="demo")
    app = create_app(service)
    app.config.update(TESTING=True)
    client = app.test_client()
    try:
        assert client.get("/").status_code == 200
        assert client.get("/create").status_code == 200
        assert client.get("/blocks").status_code == 200
        assert client.get("/help").status_code == 200
        assert client.get("/assets/css/app.css").status_code == 200

        info = client.get("/info")
        assert info.status_code == 200
        payload = info.get_json()
        assert payload["network"] == "knowledgecoin-demo"
        assert payload["node_type"] == "full"

        status = client.get("/api/node4/status")
        assert status.status_code == 200
        assert status.get_json()["node"]["id"] == 4
    finally:
        service.stop()
