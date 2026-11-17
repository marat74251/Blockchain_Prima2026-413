"""Хранение данных полного узла на диске (локальный формат;
на совместимость узлов не влияет).

    <папка>/blocks/<хэш блока>.json   по файлу на блок - основной цепи
                                      и боковых веток; содержимое -
                                      блок в формате to_dict()
    <папка>/mempool.json              массив транзакций очереди
                                      в формате to_dict()
    <папка>/peers.json                таблица соседей

Файлы - JSON в UTF-8. Запись атомарная: сначала во временный файл
<имя>.tmp, затем замена им старого файла - если узел упадёт посреди
записи, старый файл останется целым. Файлам узел не доверяет:
при запуске каждый блок заново проверяется по правилам сети.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from .block_interface import BlockInterface
from .transaction_interface import TransactionInterface


class BlockStoreInterface(ABC):
    """Файловое хранилище полного узла.

    Атрибуты:
        dir: Папка данных узла.
        blocks_dir: Папка с файлами блоков (<dir>/blocks).
        mempool_file: Файл очереди (<dir>/mempool.json).
        peers_file: Файл таблицы соседей (<dir>/peers.json).
    """
    dir: Path
    blocks_dir: Path
    mempool_file: Path
    peers_file: Path

    @abstractmethod
    def __init__(self, data_dir: str | Path):
        """Открывает хранилище; недостающие папки создаются.

        Аргументы:
            data_dir: папка данных узла.
        """
        pass

    @abstractmethod
    def save_block(self, block: BlockInterface) -> None:
        """Сохраняет блок в blocks/<хэш>.json.

        Аргументы:
            block: блок.
        """
        pass

    @abstractmethod
    def delete_block(self, block_hash: str) -> None:
        """Удаляет файл блока; отсутствие файла - не ошибка.

        Аргументы:
            block_hash: хэш блока.
        """
        pass

    @abstractmethod
    def read_blocks(self) -> list[BlockInterface]:
        """Читает все файлы блоков. Файл, который не читается
        или не проходит BlockInterface.from_dict, пропускается
        (блок потом можно скачать у соседей заново).

        Возвращает:
            list[BlockInterface]: блоки по возрастанию номера -
            родитель раньше потомка.
        """
        pass

    @abstractmethod
    def save_mempool(self, txs: list[TransactionInterface]) -> None:
        """Сохраняет очередь транзакций.

        Аргументы:
            txs: транзакции очереди по порядку.
        """
        pass

    @abstractmethod
    def read_mempool(self) -> list[TransactionInterface]:
        """Читает очередь. Записи, не прошедшие
        TransactionInterface.from_dict, пропускаются; нет файла
        или он испорчен - пустой список.

        Возвращает:
            list[TransactionInterface]: транзакции.
        """
        pass

    @abstractmethod
    def save_peers(self, peers: dict) -> None:
        """Сохраняет таблицу соседей.

        Структура словаря:
        {"http://192.168.1.10:5000": {"last_seen": 1793000000}}

        Аргументы:
            peers: адрес соседа -> время его последнего ответа.
        """
        pass

    @abstractmethod
    def read_peers(self) -> dict:
        """Читает таблицу соседей.

        Возвращает:
            dict: таблица в формате save_peers; при отсутствии
            или порче файла - пустой словарь.
        """
        pass
