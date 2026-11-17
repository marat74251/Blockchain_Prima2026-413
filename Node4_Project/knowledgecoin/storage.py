"""Атомарное файловое хранилище блоков, mempool и соседей."""
from __future__ import annotations
import json
from pathlib import Path
from interfaces.storage_interface import BlockStoreInterface
from .serialization import canonical, loads_strict
from .block import Block
from .transaction import Transaction

class BlockStore(BlockStoreInterface):
    def __init__(self, data_dir: str | Path):
        self.dir = Path(data_dir)
        self.blocks_dir = self.dir / "blocks"
        self.mempool_file = self.dir / "mempool.json"
        self.peers_file = self.dir / "peers.json"
        self.blocks_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)

    def save_block(self, block: Block) -> None:
        self._atomic_write(self.blocks_dir / f"{block.hash}.json", json.dumps(
            block.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":")))

    def delete_block(self, block_hash: str) -> None:
        (self.blocks_dir / f"{block_hash}.json").unlink(missing_ok=True)

    def read_blocks(self) -> list[Block]:
        result = []
        for path in self.blocks_dir.glob("*.json"):
            try:
                result.append(Block.from_dict(loads_strict(path.read_bytes())))
            except Exception:
                continue
        return sorted(result, key=lambda b: (b.index, b.hash))

    def save_mempool(self, txs: list[Transaction]) -> None:
        data = [tx.to_dict() for tx in txs]
        self._atomic_write(self.mempool_file, json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":")))

    def read_mempool(self) -> list[Transaction]:
        if not self.mempool_file.exists():
            return []
        try:
            values = loads_strict(self.mempool_file.read_bytes())
            if not isinstance(values, list):
                return []
            result = []
            for value in values:
                try:
                    result.append(Transaction.from_dict(value))
                except Exception:
                    continue
            return result
        except Exception:
            return []

    def save_peers(self, peers: dict) -> None:
        self._atomic_write(self.peers_file, json.dumps(peers, ensure_ascii=True, sort_keys=True, separators=(",", ":")))

    def read_peers(self) -> dict:
        if not self.peers_file.exists():
            return {}
        try:
            result = loads_strict(self.peers_file.read_bytes())
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}
