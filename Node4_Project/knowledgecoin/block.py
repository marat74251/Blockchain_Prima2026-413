"""Модель блока: заголовок и упорядоченный список транзакций."""
from __future__ import annotations
from dataclasses import dataclass
from .block_header import BlockHeader
from .transaction import Transaction
from interfaces.block_interface import BlockInterface, check_block_dict
from interfaces.transaction_interface import check_transaction_dict

@dataclass
class Block(BlockInterface):
    header: BlockHeader
    transactions: list[Transaction]

    def __post_init__(self) -> None:
        self.transactions = list(self.transactions)

    def check_structure(self) -> None:
        for transaction in self.transactions:
            check_transaction_dict(transaction.to_dict())
        super().check_structure()

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        check_block_dict(d)
        block = cls(
            header=BlockHeader.from_dict(d["header"]),
            transactions=[Transaction.from_dict(item) for item in d["transactions"]],
        )
        return block
