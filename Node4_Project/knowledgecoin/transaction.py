"""Модели входов, выходов и транзакций UTXO."""
from __future__ import annotations
from dataclasses import dataclass
from interfaces.transaction_interface import (
    TransactionInterface, TxInputInterface, TxOutputInterface,
    check_transaction_dict, check_data, NULL_TXID,
)
from interfaces.crypto_interface import KeyPairInterface
from interfaces.serialization import ValidationError
from .params import VERSION

# Контрольный публичный адрес из общей спецификации (ключ k=1).
_VALIDATION_ADDRESS = "4b0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798a4e0452c"

@dataclass(frozen=True)
class TxInput(TxInputInterface):
    txid: str
    vout: int
    signature: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "TxInput":
        # У интерфейса нет отдельного check_input_dict: валидируем
        # вход через общий строгий валидатор формата транзакции.
        probe = {
            "version": VERSION,
            "inputs": [d],
            "outputs": [{"address": _VALIDATION_ADDRESS, "amount": 1}],
            "data": "",
        }
        check_transaction_dict(probe)
        return cls(d["txid"], d["vout"], d["signature"])

@dataclass(frozen=True)
class TxOutput(TxOutputInterface):
    address: str
    amount: int

    @classmethod
    def from_dict(cls, d: dict) -> "TxOutput":
        # Выход проверяется в составе корректного обычного transaction dict.
        probe = {
            "version": VERSION,
            "inputs": [{"txid": "1" * 64, "vout": 0, "signature": "0" * 128}],
            "outputs": [d],
            "data": "",
        }
        check_transaction_dict(probe)
        return cls(d["address"], d["amount"])

@dataclass
class Transaction(TransactionInterface):
    inputs: list[TxInput]
    outputs: list[TxOutput]
    data: str = ""
    version: int = VERSION

    def __post_init__(self) -> None:
        self.inputs = list(self.inputs)
        self.outputs = list(self.outputs)
        check_data(self.data)
        # Полные проверки применяются к coinbase и к уже подписанной транзакции.
        # Кошелёк может создать обычную транзакцию с пустыми подписями до вызова sign().
        if self.is_coinbase or (self.inputs and all(item.signature for item in self.inputs)):
            check_transaction_dict(self.to_dict())

    def sign(self, keys: KeyPairInterface) -> "Transaction":
        if self.is_coinbase:
            raise ValidationError("Coinbase нельзя подписывать")
        if any(item.signature for item in self.inputs):
            raise ValidationError("Транзакция уже подписана и не может быть изменена")
        digest = self.sighash()
        self.inputs = [TxInput(item.txid, item.vout, keys.sign(digest)) for item in self.inputs]
        check_transaction_dict(self.to_dict())
        return self

    @classmethod
    def coinbase(cls, height: int, outputs: list[TxOutput], data: str = "") -> "Transaction":
        if type(height) is not int or height < 0:
            raise ValidationError("Высота coinbase должна быть неотрицательным целым числом")
        check_data(data)
        result = cls([TxInput(NULL_TXID, height, "")], list(outputs), data, VERSION)
        check_transaction_dict(result.to_dict())
        return result

    @classmethod
    def from_dict(cls, d: dict) -> "Transaction":
        check_transaction_dict(d)
        return cls(
            inputs=[TxInput.from_dict(x) for x in d["inputs"]],
            outputs=[TxOutput.from_dict(x) for x in d["outputs"]],
            data=d["data"], version=d["version"],
        )
