"""Реализация класса заголовка блока."""
from __future__ import annotations
from dataclasses import dataclass
from interfaces.block_header_interface import BlockHeaderInterface, check_header_dict

@dataclass
class BlockHeader(BlockHeaderInterface):
    version: int
    index: int
    prev_hash: str
    merkle_root: str
    timestamp: int
    target: str
    nonce: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> "BlockHeader":
        check_header_dict(d)
        return cls(
            version=d["version"], index=d["index"], prev_hash=d["prev_hash"],
            merkle_root=d["merkle_root"], timestamp=d["timestamp"],
            target=d["target"], nonce=d["nonce"],
        )
