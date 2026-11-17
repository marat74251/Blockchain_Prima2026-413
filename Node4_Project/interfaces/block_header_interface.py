"""Заголовки блоков и Proof of Work.

Хэш блока считается только от заголовка; транзакции входят в него
через корень дерева Меркла (merkle.merkle_root). В заголовке лежит
хэш предыдущего блока - так блоки сцеплены в цепочку: изменишь
старый блок - изменится его хэш - разорвётся ссылка в следующем.

Формат заголовка (JSON):
    {"version": 1, "index": 42, "prev_hash": "<64 hex>",
     "merkle_root": "<64 hex>", "timestamp": 1793000000,
     "target": "<64 hex>", "nonce": 1234567}

Общий код: проверка формата, хэш, работа, Proof of Work.
Интерфейс: создание объекта из словаря.
"""
from abc import ABC, abstractmethod

from .params import VERSION
from .serialization import expect, hash_object, is_hex, is_int, require_keys

HEADER_KEYS: set[str] = {"version", "index", "prev_hash", "merkle_root",
                         "timestamp", "target", "nonce"}
"""Поля заголовка блока - ровно эти, не больше и не меньше."""


# ====================================================================== Proof of Work

def pow_hash(header: dict) -> str:
    """Хэш, который сравнивается с target: SHA-256 канонического
    JSON заголовка - тот же, что идентификатор блока.

    Аргументы:
        header: заголовок в формате to_dict().

    Возвращает:
        str: 64 hex.
    """
    return hash_object(header)


def meets_target(header: dict) -> bool:
    """Проверяет Proof of Work: int(pow_hash(header)) <=
    int(header["target"]).

    Аргументы:
        header: заголовок в формате to_dict().

    Возвращает:
        bool: True, если условие выполнено.
    """
    return int(pow_hash(header), 16) <= int(header["target"], 16)


def work_from_target(target: int) -> int:
    """Работа блока: floor(2^256 / (target + 1)) - сколько хэшей
    в среднем нужно перебрать, чтобы найти блок с таким target.

    Аргументы:
        target: target числом.

    Возвращает:
        int: работа.
    """
    return 2 ** 256 // (target + 1)


def target_hex(target: int) -> str:
    """Записывает target как 64 hex (с ведущими нулями).

    Аргументы:
        target: target числом, 0 <= target < 2^256.

    Возвращает:
        str: 64 hex.
    """
    return f"{target:064x}"


def check_header_dict(d) -> None:
    """Строго проверяет формат заголовка, полученного по сети,
    без контекста цепи (консенсус).

    Проверки по порядку (первая нарушенная -> ValidationError):
    1. d - объект с ключами ровно HEADER_KEYS.
    2. version - целое число, равное params.VERSION.
    3. index - целое, index >= 0.
    4. prev_hash, merkle_root, target - 64 hex
       (только нижний регистр).
    5. timestamp - целое, 0 <= timestamp < 2^40.
    6. nonce - целое, 0 <= nonce < 2^64.
    "Целое" - JSON-число без дробной части и экспоненты,
    не true/false (serialization.is_int).

    Аргументы:
        d: словарь с полями заголовка.

    Исключения:
        ValidationError: формат нарушен.
    """
    require_keys(d, HEADER_KEYS, "Заголовок")
    expect(is_int(d["version"]) and d["version"] == VERSION, "Заголовок: неизвестная версия")
    expect(is_int(d["index"]) and d["index"] >= 0, "Заголовок: index")
    expect(is_hex(d["prev_hash"], 64) and is_hex(d["merkle_root"], 64) and is_hex(d["target"], 64),
           "Заголовок: хэши и target - 64 hex")
    expect(is_int(d["timestamp"]) and 0 <= d["timestamp"] < 2 ** 40, "Заголовок: timestamp - целое число")
    expect(is_int(d["nonce"]) and 0 <= d["nonce"] < 2 ** 64, "Заголовок: nonce")


class BlockHeaderInterface(ABC):
    """Интерфейс заголовка блока блокчейн-сети KnowledgeCoin.

    Атрибуты:
        index: Номер блока в цепочке, >= 0.
        version: Версия формата блока и правил протокола
            (params.VERSION).
        prev_hash: Хэш предыдущего блока, 64 hex. У генезиса -
            "0" * 64.
        merkle_root: Корень дерева Меркла по идентификаторам
            транзакций блока (merkle.merkle_root), 64 hex.
        timestamp: Время создания блока, Unix timestamp,
            0 <= timestamp < 2^40.
        target: Целевое значение Proof of Work, 64 hex.
        nonce: Целое число, 0 <= nonce < 2^64; его подбирает
            майнер.
    """
    index: int
    version: int
    prev_hash: str
    merkle_root: str
    timestamp: int
    target: str
    nonce: int = 0

    def to_dict(self) -> dict:
        """Преобразует заголовок в словарь для передачи
        по сети и сохранения.

        Структура словаря:
        {"version": 1, "index": 42, "prev_hash": "<64 hex>",
        "merkle_root": "<64 hex>", "timestamp": 1793000000,
        "target": "<64 hex>", "nonce": 1234567}

        Возвращает:
            dict: сериализованное представление заголовка.
        """
        return {"version": self.version, "index": self.index, "prev_hash": self.prev_hash,
                "merkle_root": self.merkle_root, "timestamp": self.timestamp, "target": self.target,
                "nonce": self.nonce}

    @property
    def hash(self) -> str:
        """Хэш заголовка блока: SHA-256(ASCII(canonical(to_dict()))).

        Возвращает:
            str: 64 hex.
        """
        return hash_object(self.to_dict())

    @property
    def target_int(self) -> int:
        """target числом: int(target)."""
        return int(self.target, 16)

    @property
    def work(self) -> int:
        """Работа блока: work_from_target(int(target)).

        Возвращает:
            int: работа.
        """
        return work_from_target(self.target_int)

    def check_pow(self) -> bool:
        """Проверяет Proof of Work.

        Возвращает:
            bool: True, если int(hash) <= int(target).
        """
        return meets_target(self.to_dict())

    @classmethod
    @abstractmethod
    def from_dict(cls, d: dict) -> "BlockHeaderInterface":
        """Восстанавливает заголовок из данных, полученных по сети:
        сначала check_header_dict(d), затем объект с этими полями.

        Аргументы:
            d: словарь с полями заголовка.

        Возвращает:
            BlockHeaderInterface: объект заголовка.

        Исключения:
            ValidationError: формат нарушен.
        """
        pass
