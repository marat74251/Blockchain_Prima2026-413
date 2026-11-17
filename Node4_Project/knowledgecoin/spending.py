"""Контекст траты выхода, проверяемый общим правилом протокола."""
from dataclasses import dataclass
from interfaces.spending_interface import SpendContextInterface, check_spend, LOCKS

@dataclass(frozen=True)
class SpendContext(SpendContextInterface):
    tx: object
    index: int
    output: object
    height: int
    sighash: str

__all__ = ["SpendContext", "SpendContextInterface", "check_spend", "LOCKS"]
