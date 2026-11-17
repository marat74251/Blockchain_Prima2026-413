"""Сервисный слой Узла №4: готовит данные блокчейна для интерфейса."""
from __future__ import annotations
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from knowledgecoin.full_node import FullNode
from knowledgecoin.params import PRESETS

class Node4Service:
    def __init__(self, host="127.0.0.1", port=5004, data_dir="data/node_4",
                 network="demo", peers=None, advertised_url=None):
        if network not in PRESETS:
            raise ValueError(f"Неизвестная сеть: {network}")
        self.host, self.port = host, port
        self.url = advertised_url or f"http://{host}:{port}"
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.seed_peers = list(peers or [])
        self.node = FullNode(PRESETS[network], self.data_dir, self.url, advertised_url=self.url)
        self._started = False

    def start(self):
        if not self._started:
            self._started = True
            self.node.start_background(self.seed_peers)

    def stop(self):
        self.node.stop()

    @staticmethod
    def _date(timestamp: int) -> str:
        return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%d.%m.%Y %H:%M:%S UTC")

    def block_view(self, block: Any) -> dict:
        with self.node.lock:
            transactions = []
            for tx in block.transactions:
                transactions.append({
                    "txid": tx.txid,
                    "coinbase": tx.is_coinbase,
                    "data": tx.data,
                    "inputs_count": len(tx.inputs),
                    "outputs_count": len(tx.outputs),
                    "outputs": [{"address": out.address, "amount": out.amount} for out in tx.outputs],
                })
            return {
                "index": block.index, "hash": block.hash,
                "header": block.header.to_dict(),
                "timestamp_text": self._date(block.header.timestamp),
                "transactions": transactions,
                "transactions_count": len(block.transactions),
                "size": block.size(),
                "pow_ok": block.index == 0 or block.header.check_pow(),
                "merkle_ok": block.compute_merkle_root() == block.header.merkle_root,
                "in_main_chain": self.node.bc.in_main_chain(block.hash),
                "confirmations": self.node.bc.depth(block.hash),
            }

    def blocks(self, query="") -> list[dict]:
        query = query.strip().lower()
        with self.node.lock:
            source = list(reversed(self.node.bc.chain))
        result = []
        for block in source:
            item = self.block_view(block)
            if query:
                if query.isdigit() and item["index"] != int(query):
                    continue
                if not query.isdigit() and query not in item["hash"]:
                    continue
            result.append({
                "index": item["index"], "hash": item["hash"],
                "prev_hash": item["header"]["prev_hash"],
                "timestamp_text": item["timestamp_text"],
                "transactions_count": item["transactions_count"],
                "size": item["size"], "pow_ok": item["pow_ok"],
            })
        return result

    def dashboard(self) -> dict:
        node = self.node
        with node.lock:
            tip = node.bc.tip
            peers = node.peers.as_list()
            now = int(time.time())
            peer_cards = []
            for number, peer in enumerate(peers, start=1):
                last_seen = int(peer.get("last_seen", 0))
                online = bool(last_seen and now - last_seen <= 45)
                peer_cards.append({
                    "label": f"Сосед {number}", "url": peer["url"],
                    "status": "Онлайн" if online else "Ожидает ответа",
                    "online": online,
                    "last_seen": self._date(last_seen) if last_seen else "Пока не отвечал",
                })
            mining = {
                "mode": node.mining.get("mode", "off"),
                "hashrate": node.mining.get("hashrate", 0),
                "found": node.mining.get("found", 0),
                "message": node.mining.get("message", ""),
                "template": node.mining.get("template") is not None,
                "nonce": node.mining.get("nonce", 0),
            }
            return {
                "node": {
                    "id": 4, "label": "Узел №4", "url": node.url,
                    "status": "Активен", "node_type": "Полный узел",
                    "network": node.params.name, "height": tip.index,
                    "tip_hash": tip.hash, "genesis_hash": node.genesis_hash,
                    "blocks_count": len(node.bc.chain),
                    "known_blocks_count": len(node.bc.blocks),
                    "mempool_count": len(node.bc.mempool),
                    "peer_count": len(peers),
                    "wallet_address": node.wallet.address if node.wallet else "",
                    "wallet_connected": node.wallet is not None,
                    "data_dir": str(self.data_dir),
                },
                "peers": peer_cards,
                "nodes": [{
                    "label": "Узел №4", "role": "Полный узел · текущий",
                    "status": "Текущий", "online": True, "url": node.url,
                }] + [{
                    "label": p["label"], "role": "Сосед сети", "status": p["status"],
                    "online": p["online"], "url": p["url"],
                } for p in peer_cards],
                "mining": mining,
                "owner_seed": self.seed_peers[0] if self.seed_peers else (peers[0]["url"] if peers else "Не задан"),
                "events": list(node.events)[:12],
            }

    def block_by_index(self, index: int):
        with self.node.lock:
            if index < 0 or index >= len(self.node.bc.chain):
                return None
            block = self.node.bc.chain[index]
        return self.block_view(block)

    def block_by_hash(self, block_hash: str):
        with self.node.lock:
            block = self.node.bc.blocks.get(block_hash)
        return self.block_view(block) if block else None
