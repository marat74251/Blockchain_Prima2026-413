"""Блоки.

Блок = заголовок + список транзакций. Хэш блока считается только
от заголовка, а транзакции входят в него через корень дерева Меркла.

Формат блока (JSON):
    {"header": {"version": 1, "index": 42, "prev_hash": "<64 hex>",
                "merkle_root": "<64 hex>", "timestamp": 1793000000,
                "target": "<64 hex>", "nonce": 1234567},
     "transactions": [<coinbase>, <транзакция>, ...]}

Общий код: проверка состава блока, корень и доказательство
Меркла, размер. Интерфейс: создание объекта из словаря.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from .block_header_interface import BlockHeaderInterface
from .merkle import merkle_proof, merkle_root
from .serialization import ValidationError, canonical, expect, require_keys
from .transaction_interface import TransactionInterface


def check_block_dict(d) -> None:
    """Проверяет внешний вид блока, полученного по сети
    (консенсус): d - объект с ключами ровно header
    и transactions; transactions - непустой массив. Заголовок
    и транзакции проверяются их from_dict.

    Аргументы:
        d: данные блока.

    Исключения:
        ValidationError: формат нарушен.
    """
    require_keys(d, {"header", "transactions"}, "Блок")
    expect(isinstance(d["transactions"], list) and d["transactions"], "Блок: нужен список транзакций")


class BlockInterface(ABC):
    """Интерфейс блока блокчейн-сети KnowledgeCoin.

    Атрибуты:
        header: Заголовок блока.
        transactions: Список транзакций блока; первая -
            coinbase. Число транзакций ограничено только
            размером блока (params.Params.max_block_bytes).
    """
    header: BlockHeaderInterface
    transactions: list[TransactionInterface]

    @property
    def hash(self) -> str:
        """Хэш блока.

        Возвращает:
            str: header.hash.
        """
        return self.header.hash

    @property
    def index(self) -> int:
        """Номер блока.

        Возвращает:
            int: header.index.
        """
        return self.header.index

    def to_dict(self) -> dict:
        """Преобразует полный блок в словарь.

        Структура словаря:
        {"header": заголовок, "transactions": [транзакция, ...]}
        Порядок транзакций сохраняется.

        Возвращает:
            dict: сериализованное представление блока.
        """
        return {"header": self.header.to_dict(), "transactions": [t.to_dict() for t in self.transactions]}

    def size(self) -> int:
        """Размер блока в байтах: длина canonical(to_dict())
        (канонический JSON содержит только ASCII, поэтому символ
        = байт).

        Возвращает:
            int: размер в байтах.
        """
        return len(canonical(self.to_dict()))

    def compute_merkle_root(self) -> str:
        """Вычисляет корень дерева Меркла: merkle.merkle_root от
        списка txid транзакций блока в их порядке.

        Возвращает:
            str: корень Меркла, 64 hex.
        """
        return merkle_root([t.txid for t in self.transactions])

    def proof_for(self, tx_index: int) -> list[str]:
        """Создаёт доказательство Меркла для транзакции блока:
        merkle.merkle_proof(txid транзакций блока, tx_index).

        Аргументы:
            tx_index: позиция транзакции в блоке (с 0).

        Возвращает:
            list[str]: парные хэши, необходимые для проверки
            включения транзакции (merkle.verify_merkle_proof).
        """
        return merkle_proof([t.txid for t in self.transactions], tx_index)

    def check_structure(self) -> None:
        """Проверяет внутреннюю корректность блока - правила,
        для которых не нужна цепь (консенсус). Размер блока
        проверяет BlockchainInterface.add_block (правило 3).

        Проверки по порядку (первая нарушенная -> ValidationError):
        1. Первая транзакция - coinbase (is_coinbase).
        2. Ни одна из остальных транзакций не coinbase.
        3. vout входа coinbase равен header.index.
        4. Нет двух транзакций с одинаковым txid.
        5. compute_merkle_root() = header.merkle_root.
        6. check_pow() заголовка истинно.

        Исключения:
            ValidationError: какое-либо условие нарушено.
        """
        txs = self.transactions
        expect(txs and txs[0].is_coinbase, "Первая транзакция блока должна быть coinbase")
        expect(not any(t.is_coinbase for t in txs[1:]), "Coinbase в блоке только одна")
        expect(txs[0].inputs[0].vout == self.index, "Coinbase: vout должен равняться номеру блока")
        expect(len({t.txid for t in txs}) == len(txs), "Повторяющиеся транзакции в блоке")
        expect(self.compute_merkle_root() == self.header.merkle_root, "merkle_root не совпадает с транзакциями")
        if not self.header.check_pow():
            raise ValidationError("Нет Proof-of-Work: хэш больше target")

    @classmethod
    @abstractmethod
    def from_dict(cls, d: dict) -> "BlockInterface":
        """Восстанавливает блок из данных, полученных по сети:
        check_block_dict(d), затем заголовок -
        BlockHeaderInterface.from_dict, каждая транзакция по порядку -
        TransactionInterface.from_dict. Правила состава блока
        проверяет check_structure.

        Аргументы:
            d: словарь с данными блока.

        Возвращает:
            BlockInterface: объект блока.

        Исключения:
            ValidationError: формат нарушен.
        """
        pass
