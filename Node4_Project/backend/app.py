"""Flask-приложение Узла №4: собственный UI и совместимый P2P API."""
from __future__ import annotations
from io import BytesIO
from pathlib import Path
from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from .node_service import Node4Service
from knowledgecoin.p2p_server import register_external_routes
from interfaces.serialization import ValidationError
from interfaces.transaction_interface import check_data
from interfaces.external_api_interface import normalize_url
from knowledgecoin.wallet import Wallet

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "frontend" / "templates"
STATIC_DIR = BASE_DIR / "frontend" / "static"
LOCAL_ADDRESSES = {"127.0.0.1", "::1", "localhost"}


def _json_object() -> dict:
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise ValidationError("Ожидается JSON-объект")
    return value


def create_app(service: Node4Service) -> Flask:
    node = service.node
    app = Flask(__name__, template_folder=str(TEMPLATES_DIR), static_folder=None)
    app.config["JSON_SORT_KEYS"] = True

    register_external_routes(app, node)

    @app.before_request
    def start_node_services():
        service.start()

    @app.before_request
    def protect_local_interface():
        is_ui = request.path in {"/", "/create", "/blocks", "/help"} or request.path.startswith("/api/") or request.path.startswith("/assets/")
        if is_ui and request.remote_addr not in LOCAL_ADDRESSES:
            return jsonify(error="Пользовательский интерфейс доступен только на компьютере узла"), 403
        return None

    @app.errorhandler(ValidationError)
    def validation_error(error):
        return jsonify(error=str(error)), 400

    @app.get("/")
    def dashboard_page():
        return render_template("dashboard.html", page="dashboard")

    @app.get("/create")
    def create_page():
        return render_template("create.html", page="create")

    @app.get("/blocks")
    def blocks_page():
        return render_template("blocks.html", page="blocks")

    @app.get("/help")
    def help_page():
        return render_template("help.html", page="help")

    @app.get("/assets/<path:filename>")
    def assets(filename):
        return send_from_directory(STATIC_DIR, filename)

    # ---------------------------- локальные API для интерфейса ----------------------------
    @app.get("/api/node4/status")
    def node4_status():
        return jsonify(service.dashboard())

    @app.get("/api/node4/blocks")
    def node4_blocks():
        return jsonify(blocks=service.blocks(request.args.get("q", "")))

    @app.get("/api/node4/blocks/index/<int:index>")
    def node4_block_by_index(index: int):
        block = service.block_by_index(index)
        return (jsonify(block=block), 200) if block else (jsonify(error="Блок с таким номером не найден"), 404)

    @app.get("/api/node4/blocks/hash/<block_hash>")
    def node4_block_by_hash(block_hash: str):
        block = service.block_by_hash(block_hash)
        return (jsonify(block=block), 200) if block else (jsonify(error="Блок с таким хэшем не найден"), 404)

    @app.post("/api/node4/template")
    def node4_template():
        data = _json_object()
        block_data = data.get("data", "")
        check_data(block_data)
        if node.mining.get("mode") != "off":
            return jsonify(error="Сейчас уже выполняется майнинг. Дождитесь его завершения."), 409
        address = node.reward_address()
        with node.lock:
            template = node.bc.build_template(address, data=block_data)
            node.mining["template"] = template
            node.mining["message"] = f"Шаблон блока №{template.index} подготовлен"
        node.log(f"Подготовлен шаблон блока №{template.index}")
        return jsonify(ok=True, message="Шаблон подготовлен. Для добавления блока запустите Proof-of-Work.", block={
            "index": template.index, "prev_hash": template.header.prev_hash,
            "timestamp": template.header.timestamp,
            "timestamp_text": service._date(template.header.timestamp),
            "merkle_root": template.header.merkle_root,
            "target": template.header.target,
            "transactions_count": len(template.transactions), "data": block_data,
        })

    @app.post("/api/node4/mine")
    def node4_mine():
        node.start_mining("manual")
        return jsonify(ok=True, message="Поиск nonce запущен. Это может занять некоторое время.")

    @app.post("/api/node4/mining/stop")
    def node4_stop_mining():
        node.stop_mining()
        return jsonify(ok=True, message="Остановка майнинга запрошена")

    @app.post("/api/node4/peers")
    def node4_add_peer():
        data = _json_object()
        peer_url = normalize_url(str(data.get("url", "")))
        if not node.connect(peer_url):
            return jsonify(error=f"Не удалось подключиться к {peer_url}. Проверьте адрес, порт и сеть."), 400
        if peer_url not in service.seed_peers:
            service.seed_peers.append(peer_url)
        if peer_url not in node.seed_peers:
            node.seed_peers.append(peer_url)
        return jsonify(ok=True, peers=service.dashboard()["peers"])

    @app.post("/api/node4/refresh")
    def node4_refresh():
        node.maintenance()
        return jsonify(ok=True, state=service.dashboard())

    @app.get("/api/node4/wallet-backup")
    def node4_wallet_backup():
        key_text = node.wallet_required().key_file()["file_text"]
        return send_file(BytesIO(key_text.encode("utf-8")), as_attachment=True,
                         download_name="knowledgecoin-node4.key", mimetype="text/plain")

    @app.post("/api/wallet/create")
    def wallet_create():
        with node.lock:
            wallet_info = node.create_wallet()
        return jsonify(wallet_info)

    @app.post("/api/wallet/login")
    def wallet_login():
        data = _json_object()
        key_file = data.get("key_file", "")
        with node.lock:
            wallet = node.login_wallet(key_file)
        return jsonify(ok=True, address=wallet.address)

    @app.post("/api/wallet/restore")
    def wallet_restore():
        data = _json_object()
        wallet = Wallet.from_mnemonic(data.get("mnemonic", ""))
        with node.lock:
            node.wallet = wallet
        key_file = wallet.key_file()
        return jsonify(ok=True, address=wallet.address, file_text=key_file["file_text"],
                       file_name=key_file["file_name"])

    @app.post("/api/node4/transactions")
    def create_transaction():
        data = _json_object()
        wallet = node.wallet_required()
        to_address = data.get("to_address", "")
        amount = data.get("amount")
        fee = data.get("fee")
        text = data.get("data", "")
        with node.lock:
            coins = [(txid, vout, coin.amount) for txid, vout, coin in node.bc.coins_of(wallet.address)]
            tx = wallet.build_transaction(coins, to_address, amount, fee=fee, data=text)
            status = node.bc.add_transaction(tx)
        if status == "accepted":
            node.broadcast_transaction(tx)
        return jsonify(status=status, txid=tx.txid)

    return app
