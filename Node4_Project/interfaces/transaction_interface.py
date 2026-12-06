"""Транзакция в модели UTXO.

Единой таблицы "адрес -> баланс" нет. Деньги - это выходы транзакций:
"столько-то единиц адресу такому-то". Новая транзакция тратит выходы
прошлых транзакций целиком (её входы ссылаются на них) и создаёт новые
выходы. Если тратится больше, чем нужно перевести, разница
возвращается отправителю отдельным выходом - сдачей. Всё, что
не попало в выходы, - комиссия майнеру:
    комиссия = сумма тратимых выходов - сумма выходов транзакции.

Формат транзакции (JSON):
    {"version": 1,
     "inputs":  [{"txid": "<64 hex>", "vout": 0, "signature": "<128 hex>"}],
     "outputs": [{"address": "<76 hex>", "amount": 150000000}],
     "data": "текст"}

Пример (контрольный). Ключи k = 1 (отправитель) и k = 2 (получатель),
см. crypto_interface. Неподписанная транзакция в каноническом JSON:
    {"data":"test","inputs":[{"signature":"","txid":"abab...ab (64 hex)",
    "vout":0}],"outputs":[{"address":"<адрес k=2>","amount":150000000},
    {"address":"<адрес k=1>","amount":49250000}],"version":1}
    sighash   = 6dca8650249a1d89bbe9122b4b12f7b34bc697fc98b6be6b9a23cc6414027b36
    подпись   = 7ceb7473906edbdda4262debb6e4769bd2086d7814635d877922325ba399db51
                535d4f2b3b3fee6dcf1d8523415890b4b25f1d6e5d0cc9bddffe670f48d7e5c4
    txid      = 10be0b638971f19425e590c6e0ac9f1045c26a905cad733ab90f8cb24b2b318b
    size      = 497 байт

Общий код: проверка формата, txid, sighash, размер. Интерфейс:
создание объектов (подпись, coinbase, разбор словаря).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from .crypto_interface import KeyPairInterface, is_valid_address
from .params import VERSION
from .serialization import canonical, expect, hash_object, is_hex, is_int, require_keys

NULL_TXID: str = "0" * 64
"""txid в единственном входе coinbase-транзакции."""

MAX_DATA_LENGTH: int = 100
"""Максимальная длина поля data в символах Unicode."""

MAX_INPUTS: int = 50
"""Максимальное число входов транзакции."""

MAX_OUTPUTS: int = 10
"""Максимальное число выходов транзакции."""

MAX_AMOUNT: int = 10 ** 17
"""Максимальная сумма одного выхода в единицах (больше любой
возможной эмиссии; защита от гигантских чисел из сети)."""


def check_data(data) -> None:
    """Проверяет поле data (консенсус).

    data - строка не длиннее MAX_DATA_LENGTH символов Unicode,
    и каждый символ печатный - str.isprintable(): НЕ относится
    к категориям Unicode Cc, Cf, Cs, Co, Cn, Zl, Zp, Zs, кроме
    обычного пробела U+0020, который допустим. Кириллица и эмодзи
    допустимы; перевод строки, табуляция, неразрывный пробел
    U+00A0 - нет. Категории берутся из таблиц Unicode 15.0.0
    (Python 3.12, см. __init__, "Реализация").

    Аргументы:
        data: проверяемое значение.

    Исключения:
        ValidationError: правило нарушено.
    """
    expect(isinstance(data, str) and len(data) <= MAX_DATA_LENGTH and data.isprintable(),
           f"Поле data: до {MAX_DATA_LENGTH} печатных символов (без переводов строки и табуляции)")


def check_transaction_dict(d) -> None:
    """Строго проверяет формат транзакции, полученной по сети,
    без контекста цепи (консенсус).

    Проверки по порядку (первая нарушенная -> ValidationError):
    1. d - объект; d["version"] - целое число, равное
       params.VERSION (версия проверяется первой: от неё зависит
       набор полей).
    2. Ключи d - ровно version, inputs, outputs, data.
    3. inputs - массив из 1...MAX_INPUTS элементов; outputs -
       массив из 0...MAX_OUTPUTS элементов.
    4. data проходит check_data.
    5. Каждый вход - объект ровно с ключами txid, vout,
       signature; txid - 64 hex; vout - целое,
       0 <= vout < 2^32; signature - "" или 128 hex.
    6. Каждый выход - объект ровно с ключами address, amount;
       address проходит crypto_interface.is_valid_address;
       amount - целое, 0 < amount <= MAX_AMOUNT.
    7. Если транзакция coinbase (вход ровно один и его txid -
       NULL_TXID): подпись её входа пустая.
       Иначе: выходов хотя бы один; ни один вход не ссылается
       на NULL_TXID; у всех входов непустая подпись; пары
       (txid, vout) входов не повторяются.
    "Целое" - JSON-число без дробной части и экспоненты,
    не true/false (serialization.is_int).

    Аргументы:
        d: данные транзакции.

    Исключения:
        ValidationError: формат нарушен.
    """
    expect(isinstance(d, dict), "Транзакция должна быть объектом")
    expect(is_int(d.get("version")) and d["version"] == VERSION, "Транзакция: неизвестная версия")
    require_keys(d, {"version", "inputs", "outputs", "data"}, "Транзакция")
    expect(isinstance(d["inputs"], list) and 1 <= len(d["inputs"]) <= MAX_INPUTS,
           f"Транзакция: от 1 до {MAX_INPUTS} входов")
    expect(isinstance(d["outputs"], list) and len(d["outputs"]) <= MAX_OUTPUTS,
           f"Транзакция: не больше {MAX_OUTPUTS} выходов")
    check_data(d["data"])
    for i in d["inputs"]:
        require_keys(i, {"txid", "vout", "signature"}, "Вход")
        expect(is_hex(i["txid"], 64) and is_int(i["vout"]) and 0 <= i["vout"] < 2 ** 32, "Вход: txid или vout")
        expect(i["signature"] == "" or is_hex(i["signature"], 128), "Вход: подпись - 128 hex")
    for o in d["outputs"]:
        require_keys(o, {"address", "amount"}, "Выход")
        expect(is_valid_address(o["address"]), "Выход: неверный адрес")
        expect(is_int(o["amount"]) and 0 < o["amount"] <= MAX_AMOUNT, "Выход: сумма - целое число > 0")
    inputs = d["inputs"]
    if len(inputs) == 1 and inputs[0]["txid"] == NULL_TXID:
        expect(inputs[0]["signature"] == "", "Coinbase: подписи нет")
    else:
        expect(len(d["outputs"]) >= 1, "Транзакция: нужен хотя бы один выход")
        expect(all(i["txid"] != NULL_TXID for i in inputs), "Нулевой txid бывает только у coinbase")
        expect(all(i["signature"] for i in inputs), "Транзакция не подписана")
        expect(len({(i["txid"], i["vout"]) for i in inputs}) == len(inputs), "Один выход потрачен дважды")


class TxInputInterface(ABC):
    """Вход транзакции: ссылка на тратимый выход прошлой транзакции
    и подпись его владельца. Объект неизменяемый.

    Атрибуты:
        txid: Идентификатор транзакции, которой принадлежит
            тратимый выход, 64 hex. У coinbase - NULL_TXID.
        vout: Номер тратимого выхода в списке outputs той
            транзакции (с 0), 0 <= vout < 2^32. У coinbase -
            номер блока.
        signature: Подпись владельца тратимого выхода, 128 hex;
            пустая строка до подписания и у coinbase.
    """
    txid: str
    vout: int
    signature: str = ""

    def to_dict(self) -> dict:
        """Преобразует вход в словарь.

        Структура словаря:
        {"txid": "<64 hex>", "vout": 0, "signature": "<128 hex>"}

        Возвращает:
            dict: сериализованное представление входа.
        """
        return {"txid": self.txid, "vout": self.vout, "signature": self.signature}


class TxOutputInterface(ABC):
    """Выход транзакции. Объект неизменяемый.

    Атрибуты:
        address: Адрес получателя (crypto_interface.is_valid_address).
        amount: Сумма в единицах, 0 < amount <= MAX_AMOUNT.
    """
    address: str
    amount: int

    def to_dict(self) -> dict:
        """Преобразует выход в словарь.

        Структура словаря:
        {"address": "<76 hex>", "amount": 150000000}

        Возвращает:
            dict: сериализованное представление выхода.
        """
        return {"address": self.address, "amount": self.amount}


class TransactionInterface(ABC):
    """Транзакция блокчейн-сети KnowledgeCoin.

    Атрибуты:
        inputs: Входы, от 1 до MAX_INPUTS.
        outputs: Выходы, до MAX_OUTPUTS; у обычной транзакции -
            хотя бы один, у coinbase может не быть ни одного.
        data: Текст до MAX_DATA_LENGTH печатных символов
            (check_data); можно пустой.
        version: Версия формата транзакции (params.VERSION).
    """
    inputs: Sequence[TxInputInterface]
    outputs: Sequence[TxOutputInterface]
    data: str = ""
    version: int = VERSION

    def to_dict(self) -> dict:
        """Преобразует транзакцию в словарь для передачи
        по сети, хэширования и сохранения.

        Структура словаря:
        {"version": 1, "inputs": [вход, ...],
        "outputs": [выход, ...], "data": "текст"}
        Порядок входов и выходов сохраняется.

        Возвращает:
            dict: сериализованное представление транзакции.
        """
        return {"version": self.version, "inputs": [i.to_dict() for i in self.inputs],
                "outputs": [o.to_dict() for o in self.outputs], "data": self.data}

    @property
    def txid(self) -> str:
        """Идентификатор транзакции:
        SHA-256(ASCII(canonical(to_dict()))) - вместе с подписями.
        Реализация МОЖЕТ запоминать результат, если транзакция
        уже не меняется.

        Возвращает:
            str: 64 hex.
        """
        return hash_object(self.to_dict())

    def sighash(self) -> str:
        """Вычисляет хэш, который подписывает владелец каждого входа.

        sighash = SHA-256(ASCII(canonical(D))), где D - to_dict(),
        в котором у ВСЕХ входов signature заменена на "".
        Подпись не может подписать сама себя, поэтому подписи
        обнуляются. Хэш одинаков для всех входов: подпись
        закрепляет все входы, все выходы и data, поэтому подменить
        получателя или сумму нельзя.

        Возвращает:
            str: 64 hex.
        """
        d = self.to_dict()
        for i in d["inputs"]:
            i["signature"] = ""
        return hash_object(d)

    @property
    def is_coinbase(self) -> bool:
        """Проверяет, что транзакция - coinbase.

        Возвращает:
            bool: True, если вход ровно один и его txid
            равен NULL_TXID.
        """
        return len(self.inputs) == 1 and self.inputs[0].txid == NULL_TXID

    @property
    def total_out(self) -> int:
        """Сумма amount всех выходов.

        Возвращает:
            int: сумма в единицах.
        """
        return sum(o.amount for o in self.outputs)

    def size(self) -> int:
        """Размер транзакции в байтах: длина canonical(to_dict())
        (только ASCII, поэтому символ = байт). По нему майнер
        считает комиссию за байт.

        Возвращает:
            int: размер в байтах.
        """
        return len(canonical(self.to_dict()))

    def info(self) -> dict:
        """Транзакция для показа: to_dict() плюс поля "txid",
        "coinbase" (is_coinbase) и "total_out".

        Возвращает:
            dict: сведения о транзакции.
        """
        return self.to_dict() | {"txid": self.txid, "coinbase": self.is_coinbase,
                                 "total_out": self.total_out}

    @abstractmethod
    def sign(self, keys: KeyPairInterface) -> "TransactionInterface":
        """Подписывает все входы одним ключом: signature каждого
        входа = keys.sign(sighash()). После этого txid меняется
        (в него входят подписи). Подписанную транзакцию НЕЛЬЗЯ
        менять: подпись перестанет быть верной, поэтому
        реализации СЛЕДУЕТ запрещать изменения после подписи.

        Аргументы:
            keys: пара ключей владельца всех тратимых выходов.

        Возвращает:
            TransactionInterface: эта же транзакция.

        Исключения:
            ValidationError: транзакция - coinbase (её не
                подписывают) или уже подписана.
        """
        pass

    @classmethod
    @abstractmethod
    def coinbase(cls, height: int, outputs: list[TxOutputInterface],
                 data: str = "") -> "TransactionInterface":
        """Создаёт coinbase - первую транзакцию блока, единственный
        способ появления новых монет.

        Единственный вход: {"txid": NULL_TXID, "vout": height,
        "signature": ""}. Номер блока во vout делает txid coinbase
        разных блоков разными.

        Аргументы:
            height: номер блока.
            outputs: выходы (награда майнеру).
            data: текст майнера.

        Возвращает:
            TransactionInterface: coinbase-транзакция.
        """
        pass

    @classmethod
    @abstractmethod
    def from_dict(cls, d: dict) -> "TransactionInterface":
        """Восстанавливает транзакцию из данных, полученных
        по сети: сначала check_transaction_dict(d), затем объект
        с теми же полями в том же порядке.

        Аргументы:
            d: данные транзакции.

        Возвращает:
            TransactionInterface: объект транзакции.

        Исключения:
            ValidationError: формат нарушен.
        """
        pass
