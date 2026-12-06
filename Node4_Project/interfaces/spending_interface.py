"""Условие траты выхода (консенсус).

Кто может потратить выход, решается по префиксу адреса этого
выхода (первые 2 символа). Сейчас тип один:

    "4b" - адрес = открытый ключ; выход может потратить владелец
           ключа: подпись входа верна для sighash тратящей
           транзакции и открытого ключа из адреса
           (crypto_interface.verify).

Выход с другим префиксом в цепь попасть не может (адрес невалиден).
Задел на будущее: новый тип выхода ("5c" - хэш скрипта,
crypto_interface.SCRIPT_ADDRESS_VERSION) вводится новой версией
транзакции и новым правилом в LOCKS.

Общий код: правила траты и их выбор. Интерфейс: контекст траты.
"""
from __future__ import annotations

from abc import ABC
from collections.abc import Callable

from .crypto_interface import ADDRESS_VERSION, verify
from .serialization import ValidationError, expect
from .transaction_interface import TransactionInterface, TxInputInterface, TxOutputInterface


class SpendContextInterface(ABC):
    """Всё, что известно о трате одного выхода.

    Правило траты ОБЯЗАНО зависеть только от этих данных:
    никакого системного времени, случайности и состояния узла -
    иначе узлы разойдутся во мнениях. Объект неизменяемый.

    Атрибуты:
        tx: Тратящая транзакция целиком.
        index: Номер проверяемого входа в tx.inputs (с 0).
        output: Тратимый выход.
        height: Номер блока, в который попадает транзакция.
        sighash: tx.sighash(); вычисляется один раз на транзакцию.
    """
    tx: TransactionInterface
    index: int
    output: TxOutputInterface
    height: int
    sighash: str

    @property
    def input(self) -> TxInputInterface:
        """Проверяемый вход.

        Возвращает:
            TxInputInterface: вход номер index транзакции tx.
        """
        return self.tx.inputs[self.index]


def _check_key_signature(ctx: SpendContextInterface) -> None:
    """Адрес "4b...": подпись входа сделана ключом из адреса выхода."""
    expect(verify(ctx.output.address, ctx.sighash, ctx.input.signature),
           f"Вход {ctx.index}: подпись не принадлежит владельцу выхода")


LOCKS: dict[str, Callable[[SpendContextInterface], None]] = {
    ADDRESS_VERSION: _check_key_signature,
}
"""Префикс адреса выхода -> правило траты. Сейчас одна запись:
"4b" -> подпись входа ctx.input.signature верна для адреса
ctx.output.address и хэша ctx.sighash."""


def check_spend(ctx: SpendContextInterface) -> None:
    """Проверяет право входа ctx.index тратить выход ctx.output:
    выбирает правило по первым 2 символам ctx.output.address
    и применяет его.

    Аргументы:
        ctx: контекст траты.

    Исключения:
        ValidationError: тип выхода неизвестен или правило
            не выполнено (подпись не принадлежит владельцу).
    """
    rule = LOCKS.get(ctx.output.address[:2])
    if rule is None:
        raise ValidationError(f"Вход {ctx.index}: неизвестный тип выхода")
    rule(ctx)
