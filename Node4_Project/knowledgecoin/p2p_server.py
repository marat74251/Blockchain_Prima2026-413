"""Маршруты внешнего API KnowledgeCoin (совместимость между полными узлами)."""
from __future__ import annotations
from flask import Flask, jsonify, request
from interfaces.external_api_interface import ExternalAPIInterface, normalize_url, HEADERS_LIMIT, LOCATOR_LIMIT, PROTOCOL_VERSION
from interfaces.crypto_interface import normalize_address
from .serialization import parse_json, ValidationError
from .transaction import Transaction
from .block import Block

class ExternalAPI(ExternalAPIInterface):
    """Реализация контракта ExternalAPIInterface для одного полного узла."""
    def __init__(self, node):
        self.node = node

    def info(self) -> dict:
        with self.node.lock:
            bc = self.node.bc
            return {"network": self.node.params.name, "version": PROTOCOL_VERSION,
                    "node_type": "full", "url": self.node.url, "height": bc.height,
                    "tip": bc.tip.hash, "work": str(bc.chainwork[bc.tip.hash]),
                    "genesis": self.node.genesis_hash}

    def get_peers(self) -> dict:
        return {"peers": self.node.peers.as_list()}

    def post_peers(self) -> dict:
        data = parse_json(request.get_data())
        if not isinstance(data, dict):
            raise ValidationError("Тело запроса должно быть JSON-объектом")
        peer_url = normalize_url(data.get("url", ""))
        info = self.node.check_peer(peer_url)
        if info:
            self.node.register_peer(peer_url, info)
        return self.get_peers()

    def post_tx(self) -> dict:
        data = parse_json(request.get_data())
        if not isinstance(data, dict):
            raise ValidationError("Тело запроса должно быть JSON-объектом")
        if "transaction" not in data:
            raise ValidationError("Ожидается поле transaction")
        tx = Transaction.from_dict(data["transaction"])
        source = data.get("from")
        try:
            with self.node.lock:
                status = self.node.bc.add_transaction(tx)
        except ValidationError as exc:
            return {"status": "rejected", "reason": str(exc)}, 400
        if status == "accepted":
            self.node.log(f"Получена транзакция {tx.txid[:12]}")
            self.node.broadcast_transaction(tx, exclude=source)
        return {"status": status, "txid": tx.txid}

    def post_block(self) -> dict:
        data = parse_json(request.get_data())
        if not isinstance(data, dict):
            raise ValidationError("Тело запроса должно быть JSON-объектом")
        if "block" not in data:
            raise ValidationError("Ожидается поле block")
        block = Block.from_dict(data["block"])
        source = data.get("from")
        try:
            with self.node.lock:
                status = self.node.bc.add_block(block)
                adopted = list(self.node.bc.adopted_orphans)
                self.node.bc.adopted_orphans.clear()
        except ValidationError as exc:
            return {"status": "rejected", "reason": str(exc)}, 400
        if status in ("accepted", "side"):
            self.node.log(f"Получен блок №{block.index}: {status}")
            self.node.broadcast_block(block, exclude=source)
            for orphan in adopted:
                self.node.broadcast_block(orphan, exclude=source)
        elif status == "orphan" and source:
            try:
                self.node.sync_from(normalize_url(source))
            except ValidationError:
                pass
        return {"status": status, "hash": block.hash}

    def get_block(self, block_hash: str) -> dict:
        with self.node.lock:
            block = self.node.bc.blocks.get(block_hash)
            if block is None:
                raise LookupError("Блок не найден")
            return {"block": block.to_dict()}

    def get_headers(self) -> dict:
        locator_raw = request.args.get("locator", "")
        locator = [h for h in locator_raw.split(",") if len(h) == 64 and all(c in "0123456789abcdef" for c in h)][:LOCATOR_LIMIT]
        raw_limit = request.args.get("limit", str(HEADERS_LIMIT))
        try:
            limit = max(1, min(HEADERS_LIMIT, int(raw_limit)))
        except (TypeError, ValueError):
            limit = HEADERS_LIMIT
        with self.node.lock:
            return {"headers": self.node.bc.headers_after(locator, limit)}

    def get_mempool(self) -> dict:
        with self.node.lock:
            return {"transactions": [tx.to_dict() for tx in self.node.bc.mempool]}

    def address_utxos(self, address: str) -> dict:
        address = normalize_address(address)
        with self.node.lock:
            return self._address_utxos_locked(address)

    def _address_utxos_locked(self, address: str) -> dict:
        result = []
        for txid, vout, coin in self.node.bc.coins_of(address):
            found = self.node.bc.find_transaction(txid)
            if found is None:
                continue
            block, tx_index = found
            tx = block.transactions[tx_index]
            result.append({"tx": tx.to_dict(), "block_hash": block.hash,
                           "tx_index": tx_index, "merkle_proof": block.proof_for(tx_index),
                           "vout": vout})
        result.sort(key=lambda item: (self.node.bc.blocks[item["block_hash"]].index,
                                      item["tx_index"], item["vout"]))
        return {"utxos": result}

    def address_history(self, address: str) -> dict:
        address = normalize_address(address)
        with self.node.lock:
            return self._address_history_locked(address)

    def _address_history_locked(self, address: str) -> dict:
        history, seen = [], set()
        for block in self.node.bc.chain:
            for tx_index, tx in enumerate(block.transactions):
                involved = any(o.address == address for o in tx.outputs)
                if not involved:
                    for item in tx.inputs:
                        prev = self.node.bc.find_transaction(item.txid)
                        if prev and item.vout < len(prev[0].transactions[prev[1]].outputs):
                            if prev[0].transactions[prev[1]].outputs[item.vout].address == address:
                                involved = True
                                break
                if involved and tx.txid not in seen:
                    seen.add(tx.txid)
                    history.append({"tx": tx.to_dict(), "block_hash": block.hash,
                                    "tx_index": tx_index, "merkle_proof": block.proof_for(tx_index)})
        pending = []
        for tx in self.node.bc.mempool:
            involved = any(o.address == address for o in tx.outputs)
            if not involved:
                for item in tx.inputs:
                    coin = self.node.bc.utxo.get((item.txid, item.vout))
                    if coin and coin.address == address:
                        involved = True
                        break
            if involved:
                pending.append(tx.to_dict())
        return {"history": history, "mempool": pending}


def register_external_routes(app: Flask, node) -> None:
    """Добавляет согласованные спецификацией P2P/SPV-маршруты в Flask app."""
    api = ExternalAPI(node)

    def run(method, *args):
        try:
            result = method(*args)
            if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], int):
                return jsonify(result[0]), result[1]
            return jsonify(result)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            if getattr(method, "__name__", "") in {"post_tx", "post_block"}:
                return jsonify(status="rejected", reason=str(exc)), 400
            return jsonify(error=str(exc)), 400

    app.add_url_rule("/info", "p2p_info", lambda: run(api.info), methods=["GET"])
    app.add_url_rule("/peers", "p2p_get_peers", lambda: run(api.get_peers), methods=["GET"])
    app.add_url_rule("/peers", "p2p_post_peers", lambda: run(api.post_peers), methods=["POST"])
    app.add_url_rule("/tx", "p2p_post_tx", lambda: run(api.post_tx), methods=["POST"])
    app.add_url_rule("/block", "p2p_post_block", lambda: run(api.post_block), methods=["POST"])
    app.add_url_rule("/block/<block_hash>", "p2p_get_block", lambda block_hash: run(api.get_block, block_hash), methods=["GET"])
    app.add_url_rule("/headers", "p2p_get_headers", lambda: run(api.get_headers), methods=["GET"])
    app.add_url_rule("/mempool", "p2p_get_mempool", lambda: run(api.get_mempool), methods=["GET"])
    app.add_url_rule("/address/<address>/utxos", "p2p_address_utxos", lambda address: run(api.address_utxos, address), methods=["GET"])
    app.add_url_rule("/address/<address>/history", "p2p_address_history", lambda address: run(api.address_history, address), methods=["GET"])


def create_app(node) -> Flask:
    """Минимальное приложение, содержащее только внешний API узла."""
    app = Flask(__name__)
    register_external_routes(app, node)
    return app
