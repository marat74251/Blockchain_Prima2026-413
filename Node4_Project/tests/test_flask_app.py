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
        dashboard_page = client.get("/")
        assert dashboard_page.status_code == 200
        dashboard_html = dashboard_page.get_data(as_text=True)
        assert "Отправка транзакции" in dashboard_html
        assert "Необработанные транзакции" in dashboard_html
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

        no_wallet_balance = client.get("/api/node4/wallet/balance")
        assert no_wallet_balance.status_code == 400

        mempool = client.get("/api/node4/mempool")
        assert mempool.status_code == 200
        assert mempool.get_json() == {"transactions": [], "count": 0}

        unknown = client.get("/api/node4/transactions/" + "a" * 64 + "/status")
        assert unknown.status_code == 200
        assert unknown.get_json()["found"] is False

        from backend.app import _kc_to_units, _units_to_kc
        from interfaces.serialization import ValidationError
        assert _kc_to_units("1.25", "Сумма") == 125_000_000
        assert _kc_to_units("0.0001", "Комиссия", allow_zero=True) == 10_000
        assert _units_to_kc(125_000_000) == "1.25"
        with pytest.raises(ValidationError):
            _kc_to_units("0.000000001", "Сумма")
        with pytest.raises(ValidationError):
            _kc_to_units("-1", "Сумма")
    finally:
        service.stop()


def test_wallet_transaction_submission_mempool_and_status(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    from backend.app import create_app
    from backend.node_service import Node4Service
    from knowledgecoin.wallet import Wallet

    service = Node4Service(data_dir=tmp_path, network="demo")
    app = create_app(service)
    app.config.update(TESTING=True)
    client = app.test_client()
    captured = {}
    try:
        created = client.post("/api/wallet/create", json={})
        assert created.status_code == 200
        sender = service.node.wallet
        receiver = Wallet.create()

        # Даём тесту один доступный выход; проверка транзакции и подписи
        # при этом выполняется настоящим Wallet/Transaction.
        monkeypatch.setattr(
            service.node.bc,
            "coins_of",
            lambda address: [("a" * 64, 0, 300_000_000)] if address == sender.address else [],
        )
        monkeypatch.setattr(
            service.node.bc,
            "add_transaction",
            lambda tx: captured.setdefault("tx", tx) and "accepted",
        )
        monkeypatch.setattr(service.node.bc, "fee_of", lambda tx: 10_000)
        monkeypatch.setattr(service.node, "broadcast_transaction", lambda tx, exclude=None: None)

        response = client.post(
            "/api/node4/transactions",
            json={
                "to_address": receiver.address,
                "amount_kc": "1.25",
                "fee_kc": "0.0001",
                "data": "test transfer",
            },
        )
        assert response.status_code == 200
        result = response.get_json()
        assert result["status"] == "accepted"
        assert result["txid"] == captured["tx"].txid
        assert captured["tx"].inputs[0].signature
        assert captured["tx"].outputs[0].address == receiver.address
        assert captured["tx"].outputs[0].amount == 125_000_000

        service.node.bc.mempool = [captured["tx"]]
        mempool_response = client.get("/api/node4/mempool")
        assert mempool_response.status_code == 200
        mempool_data = mempool_response.get_json()
        assert mempool_data["count"] == 1
        assert mempool_data["transactions"][0]["txid"] == result["txid"]
        assert mempool_data["transactions"][0]["outputs"][0]["amount_kc"] == "1.25"

        monkeypatch.setattr(
            service.node.bc,
            "transaction_status",
            lambda txid: {
                "status": "mempool",
                "transaction": captured["tx"].info(),
                "fee": 10_000,
            } if txid == result["txid"] else None,
        )
        status_response = client.get(f"/api/node4/transactions/{result['txid']}/status")
        assert status_response.status_code == 200
        assert status_response.get_json()["found"] is True
        assert status_response.get_json()["status"] == "mempool"
        assert status_response.get_json()["fee_kc"] == "0.0001"
    finally:
        service.stop()
