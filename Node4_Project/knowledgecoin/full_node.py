"""Сетевой процесс полного узла: peers, синхронизация, gossip и майнинг."""
from __future__ import annotations
from collections import deque
from pathlib import Path
import threading
import time
from typing import Any
import requests
from .blockchain import Blockchain
from .params import Params
from .wallet import Wallet
from interfaces.external_api_interface import normalize_url, TIMEOUT
from interfaces.serialization import ValidationError, parse_json
from .block import Block
from .transaction import Transaction
from .block_header import BlockHeader
from .miner import mine

class PeerBook:
    def __init__(self, initial: dict | None = None, save_callback=None):
        self._peers = {}
        for raw_url, metadata in (initial or {}).items():
            try:
                url = normalize_url(raw_url)
                last_seen = int(metadata.get("last_seen", 0)) if isinstance(metadata, dict) else 0
            except (ValidationError, TypeError, ValueError, AttributeError):
                continue
            self._peers[url] = {"last_seen": max(0, last_seen)}
        self._save_callback = save_callback

    def add(self, url: str, last_seen: int | None = None) -> None:
        self._peers[url] = {"last_seen": int(time.time()) if last_seen is None else int(last_seen)}
        self._save()

    def remove(self, url: str) -> None:
        self._peers.pop(url, None)
        self._save()

    def mark_seen(self, url: str) -> None:
        if url in self._peers:
            self._peers[url]["last_seen"] = int(time.time())
            self._save()

    def as_list(self) -> list[dict]:
        return [{"url": url, "last_seen": row.get("last_seen", 0)} for url, row in sorted(self._peers.items())]

    def urls(self) -> list[str]:
        return sorted(self._peers)

    def _save(self) -> None:
        if self._save_callback:
            self._save_callback(self._peers)

class FullNode:
    def __init__(self, params: Params, data_dir: str | Path, url: str,
                 advertised_url: str | None = None):
        self.params = params
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.url = normalize_url(advertised_url or url)
        self.bc = Blockchain(params, self.data_dir)
        self.genesis_hash = self.bc.chain[0].hash
        self.lock = threading.RLock()
        self.events = deque(maxlen=40)
        self.wallet: Wallet | None = None
        self._saved_peers = self.bc.store.read_peers() if self.bc.store else {}
        self.peers = PeerBook(self._saved_peers, self.bc.store.save_peers if self.bc.store else None)
        self._failures: dict[str, int] = {}
        self.seed_peers: list[str] = []
        self._stop = threading.Event()
        self._maintenance_thread: threading.Thread | None = None
        self._mining_thread: threading.Thread | None = None
        self._mining_stop = threading.Event()
        self.mining: dict[str, Any] = {
            "mode": "off", "hashrate": 0, "found": 0, "message": "Ожидание",
            "template": None, "nonce": 0,
        }
        self.log(f"Узел №4 инициализирован в сети {params.name}")

    def log(self, message: str) -> None:
        self.events.appendleft({"time": int(time.time()), "message": str(message)})

    def wallet_required(self) -> Wallet:
        if self.wallet is None:
            raise ValidationError("Сначала создайте кошелёк или войдите по файлу ключа")
        return self.wallet

    def reward_address(self) -> str:
        return self.wallet_required().address

    def create_wallet(self) -> dict:
        self.wallet = Wallet.create()
        self.log("Создан новый локальный кошелёк")
        return self.wallet.key_file() | {"address": self.wallet.address, "mnemonic": self.wallet.recovery_phrase()}

    def login_wallet(self, key_file_text: str) -> Wallet:
        self.wallet = Wallet.from_key_file(key_file_text)
        self.log("Выполнен вход в кошелёк")
        return self.wallet

    def check_peer(self, peer_url: str) -> dict | None:
        peer_url = normalize_url(peer_url)
        if peer_url == self.url:
            return None
        try:
            response = requests.get(peer_url + "/info", timeout=TIMEOUT)
            response.raise_for_status()
            info = parse_json(response.content)
        except (requests.RequestException, ValueError):
            return None
        if not isinstance(info, dict):
            return None
        if info.get("network") != self.params.name or info.get("genesis") != self.genesis_hash:
            return None
        return info

    def register_peer(self, peer_url: str, info: dict | None = None) -> bool:
        peer_url = normalize_url(peer_url)
        if peer_url == self.url:
            return False
        info = info or self.check_peer(peer_url)
        if not info or info.get("network") != self.params.name or info.get("genesis") != self.genesis_hash:
            return False
        self.peers.add(peer_url)
        self._failures[peer_url] = 0
        return True

    def connect(self, peer_url: str) -> bool:
        peer_url = normalize_url(peer_url)
        info = self.check_peer(peer_url)
        if info is None:
            return False
        self.register_peer(peer_url, info)
        try:
            requests.post(peer_url + "/peers", json={"url": self.url}, timeout=TIMEOUT).raise_for_status()
        except requests.RequestException:
            # Сам узел уже проверен; ошибка представления не отменяет добавление.
            pass
        self.sync_from(peer_url)
        self.log(f"Подключён сосед {peer_url}")
        return True

    def sync_from(self, peer_url: str) -> None:
        peer_url = normalize_url(peer_url)
        locator = self.bc.locator()
        last_page_first = None
        for _ in range(20):
            try:
                response = requests.get(
                    peer_url + "/headers",
                    params={"locator": ",".join(locator), "limit": 500}, timeout=TIMEOUT,
                )
                response.raise_for_status()
                payload = parse_json(response.content)
                rows = payload.get("headers", []) if isinstance(payload, dict) else []
            except (requests.RequestException, ValueError):
                return
            if not isinstance(rows, list) or not rows:
                return
            try:
                first_hash = BlockHeader.from_dict(rows[0]).hash
            except ValidationError:
                return
            if first_hash == last_page_first:
                return
            last_page_first = first_hash
            last_hash = None
            for row in rows:
                try:
                    header = BlockHeader.from_dict(row)
                    if header.hash in self.bc.blocks:
                        last_hash = header.hash
                        continue
                    fetched = requests.get(peer_url + "/block/" + header.hash, timeout=TIMEOUT)
                    fetched.raise_for_status()
                    block_data = parse_json(fetched.content).get("block")
                    block = Block.from_dict(block_data)
                    if block.hash != header.hash:
                        raise ValidationError("Сосед вернул блок с другим хэшем")
                    with self.lock:
                        self.bc.add_block(block)
                    last_hash = block.hash
                except (requests.RequestException, ValueError, KeyError, ValidationError):
                    return
            if len(rows) < 500 or not last_hash:
                return
            locator = [last_hash, *self.bc.locator()]

    def broadcast_transaction(self, tx: Transaction, exclude: str | None = None) -> None:
        for peer in self.peers.urls():
            if peer == exclude:
                continue
            try:
                requests.post(peer + "/tx", json={"transaction": tx.to_dict(), "from": self.url}, timeout=TIMEOUT)
            except requests.RequestException:
                continue

    def broadcast_block(self, block: Block, exclude: str | None = None) -> None:
        for peer in self.peers.urls():
            if peer == exclude:
                continue
            try:
                requests.post(peer + "/block", json={"block": block.to_dict(), "from": self.url}, timeout=TIMEOUT)
            except requests.RequestException:
                continue

    def maintenance(self) -> None:
        for peer in self.peers.urls():
            info = self.check_peer(peer)
            if info is None:
                self._failures[peer] = self._failures.get(peer, 0) + 1
                if self._failures[peer] >= 3:
                    self.peers.remove(peer)
                    self.log(f"Сосед удалён после трёх неудачных проверок: {peer}")
                continue
            self._failures[peer] = 0
            self.peers.mark_seen(peer)
            try:
                if int(info.get("work", "0")) > self.bc.chainwork[self.bc.tip.hash]:
                    self.sync_from(peer)
            except (ValueError, KeyError):
                continue
        # Если список соседей опустел, снова пробуем известные seed-адреса.
        if not self.peers.urls():
            for seed in self.seed_peers:
                try:
                    self.connect(seed)
                except (ValidationError, requests.RequestException):
                    continue
        # Забираем несколько дополнительных адресов у первого доступного соседа.
        if self.peers.urls():
            peer = self.peers.urls()[0]
            try:
                answer = parse_json(requests.get(peer + "/peers", timeout=TIMEOUT).content)
                rows = answer.get("peers", []) if isinstance(answer, dict) else []
                for row in rows[:20]:
                    if not isinstance(row, dict):
                        continue
                    candidate = normalize_url(row.get("url", ""))
                    if candidate not in self.peers.urls() and candidate != self.url:
                        self.connect(candidate)
            except (requests.RequestException, ValueError, ValidationError, AttributeError):
                pass

    def start_background(self, seed_peers: list[str] | None = None) -> None:
        self.seed_peers = []
        for raw_seed in seed_peers or []:
            try:
                seed = normalize_url(raw_seed)
                if seed not in self.seed_peers and seed != self.url:
                    self.seed_peers.append(seed)
            except ValidationError as exc:
                self.log(f"Некорректный адрес seed-узла: {exc}")
        for seed in self.seed_peers:
            try:
                self.connect(seed)
            except ValidationError as exc:
                self.log(str(exc))
        if self._maintenance_thread and self._maintenance_thread.is_alive():
            return
        self._stop.clear()
        def loop():
            while not self._stop.wait(15):
                self.maintenance()
        self._maintenance_thread = threading.Thread(target=loop, name="node4-maintenance", daemon=True)
        self._maintenance_thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.stop_mining()

    def start_mining(self, mode: str = "manual") -> None:
        if self.mining.get("template") is None:
            raise ValidationError("Сначала подготовьте шаблон блока")
        if self.mining.get("mode") != "off":
            raise ValidationError("Майнинг уже выполняется")
        template: Block = self.mining["template"]
        self._mining_stop.clear()
        self.mining.update(mode=mode, hashrate=0, nonce=0, message="Выполняется Proof-of-Work")
        self.log(f"Начат Proof-of-Work для блока №{template.index}")

        def worker():
            started = time.monotonic()
            last_update = started
            count = 0
            try:
                for found_nonce, checked in mine(template, self._mining_stop, batch_size=20_000):
                    count += checked
                    now = time.monotonic()
                    if now - last_update >= 0.5:
                        self.mining["hashrate"] = int(count / max(0.001, now - started))
                        self.mining["nonce"] = template.header.nonce
                        last_update = now
                    if found_nonce is not None:
                        with self.lock:
                            result = self.bc.add_block(template)
                        self.mining["found"] += 1
                        self.mining["message"] = f"Блок №{template.index} добавлен ({result})"
                        self.mining["template"] = None
                        self.log(self.mining["message"])
                        self.broadcast_block(template)
                        adopted = list(self.bc.adopted_orphans)
                        self.bc.adopted_orphans.clear()
                        for orphan in adopted:
                            self.broadcast_block(orphan)
                        break
                else:
                    self.mining["message"] = "Поиск Proof-of-Work остановлен"
            except Exception as exc:
                self.mining["message"] = f"Ошибка майнинга: {exc}"
                self.log(self.mining["message"])
            finally:
                self.mining["mode"] = "off"
                self.mining["hashrate"] = 0
        self._mining_thread = threading.Thread(target=worker, name="node4-miner", daemon=True)
        self._mining_thread.start()

    def stop_mining(self) -> None:
        self._mining_stop.set()
        if self.mining.get("mode") != "off":
            self.mining["message"] = "Остановка майнинга запрошена"

