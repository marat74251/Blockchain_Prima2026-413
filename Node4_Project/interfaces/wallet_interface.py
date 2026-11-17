"""Кошелёк: вход, файл ключа, фраза восстановления, выбор монет,
сдача, подпись.

Общий для полного узла и лёгкого кошелька: разница только в том,
откуда берутся монеты (UTXO). Закрытый ключ живёт только в памяти
программы и в сеть не уходит - уходит лишь подпись.

Файл ключа и фраза восстановления - локальные форматы кошелька
(в сеть не передаются). Программы их на диск не пишут: при создании
кошелька файл отдаётся браузеру на скачивание, фраза показывается
владельцу; при входе прикладывается файл или вводится фраза.
Файл не зашифрован: кто владеет файлом, тот владеет монетами.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from .crypto_interface import KeyPairInterface
from .transaction_interface import TransactionInterface

KEY_FILE_HEADER: str = "# KnowledgeCoin — файл ключа кошелька"
"""Первая строка файла ключа."""

MAX_KEY_FILE_SIZE: int = 4096
"""Максимальный размер файла ключа в символах."""


class WalletInterface(ABC):
    """Интерфейс локального кошелька KnowledgeCoin.

    Атрибуты:
        keys: Пара ключей владельца.
    """
    keys: KeyPairInterface

    @classmethod
    @abstractmethod
    def create(cls) -> "WalletInterface":
        """Создаёт кошелёк с новой случайной парой ключей
        (KeyPair.generate).

        Возвращает:
            WalletInterface: новый кошелёк.
        """
        pass

    @classmethod
    @abstractmethod
    def from_secret(cls, secret: str) -> "WalletInterface":
        """Входит по секретному идентификатору (KeyPair.from_secret).

        Аргументы:
            secret: секретный идентификатор (74 hex).

        Возвращает:
            WalletInterface: кошелёк.

        Исключения:
            ValidationError: неверный секрет.
        """
        pass

    @classmethod
    @abstractmethod
    def from_key_file(cls, text: str) -> "WalletInterface":
        """Входит по содержимому файла ключа.

        Разбор:
        1. Текст - строка не длиннее MAX_KEY_FILE_SIZE символов.
        2. Строки обрезаются по краям; пустые и начинающиеся с "#"
           пропускаются.
        3. Строка с ":" - поле "имя: значение" (имя без учёта
           регистра, значение обрезается по краям); строка без ":"
           - "голая".
        4. Секрет - значение поля secret; если его нет - единственная
           голая строка длиной 74 символа.
        5. Секрет проверяется KeyPair.from_secret.
        6. Если есть поле address, оно (без учёта регистра) ОБЯЗАНО
           совпасть с адресом, вычисленным из секрета.

        Аргументы:
            text: содержимое файла.

        Возвращает:
            WalletInterface: кошелёк.

        Исключения:
            ValidationError: это не файл ключа, неверный секрет
                или адрес не соответствует секрету.
        """
        pass

    @classmethod
    @abstractmethod
    def from_mnemonic(cls, text: str) -> "WalletInterface":
        """Входит по фразе восстановления из 24 слов: ключ =
        mnemonic.words_to_key(text), затем как from_secret для
        crypto_interface.wrap("80", ключ).

        Аргументы:
            text: фраза восстановления.

        Возвращает:
            WalletInterface: кошелёк.

        Исключения:
            ValidationError: неверная фраза или ключ вне диапазона.
        """
        pass

    @property
    @abstractmethod
    def address(self) -> str:
        """Адрес владельца.

        Возвращает:
            str: keys.address.
        """
        pass

    @abstractmethod
    def recovery_phrase(self) -> str:
        """Фраза восстановления: mnemonic.key_to_words от закрытого
        ключа.

        Возвращает:
            str: 24 слова через один пробел.
        """
        pass

    @abstractmethod
    def key_file(self) -> dict[str, str]:
        """Готовит файл ключа для скачивания через браузер.

        Имя файла: "knowledgecoin-" + 10 символов адреса после
        префикса "4b" + ".key". Содержимое - 5 строк, каждая
        заканчивается переводом строки "\\n":
            # KnowledgeCoin — файл ключа кошелька
            # Кто владеет этим файлом, тот владеет монетами. Не передавайте его никому.
            # Если потеряете файл, секрет и фразу восстановления — доступ к монетам будет утрачен.
            address: <адрес>
            secret: <секретный идентификатор>

        Структура словаря:
        {"file_name": "knowledgecoin-0279be667e.key",
        "file_text": "<содержимое>"}
        В строках файла - длинное тире U+2014.

        Возвращает:
            dict[str, str]: имя и содержимое файла.
        """
        pass

    @abstractmethod
    def build_transaction(self, coins: list[tuple[str, int, int]], to_address: str,
                          amount: int, fee: int | None = None,
                          data: str = "") -> TransactionInterface:
        """Собирает и подписывает перевод.

        1. to_address проверяется crypto_interface.normalize_address;
           amount - целое > 0; data проходит
           transaction_interface.check_data.
        2. fee - целое >= 0; если не задана (None) - комиссия
           по умолчанию, которую выбирает реализация (локально).
        3. Монеты перебираются по убыванию суммы и берутся во входы,
           пока набранное меньше amount + fee.
        4. Выходы: получателю amount; если набрано больше
           amount + fee - второй выход, сдача, на свой адрес.
        5. Транзакция подписывается (TransactionInterface.sign).
        Транзакция при этом никуда не отправляется.

        Аргументы:
            coins: доступные монеты владельца: [(txid, vout, сумма)];
                пары (txid, vout) не повторяются.
            to_address: адрес получателя.
            amount: сумма перевода в единицах.
            fee: комиссия в единицах или None.
            data: текст транзакции.

        Возвращает:
            TransactionInterface: подписанная транзакция.

        Исключения:
            ValidationError: неверный адрес, сумма, комиссия, data
                или монеты либо недостаточно средств.
        """
        pass
