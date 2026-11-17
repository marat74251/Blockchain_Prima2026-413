"""Майнинг - подбор nonce, при котором хэш заголовка не больше
target (общий код).

Найти такой nonce можно только перебором: в среднем
floor(2^256 / (int(target) + 1)) попыток. Проверить - одним хэшем.
Порядок перебора на совместимость не влияет, поэтому реализация
МОЖЕТ майнить по-своему; здесь - простой и достаточно быстрый
вариант.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable

from .block_interface import BlockInterface
from .serialization import ValidationError, canonical

CHECK_EVERY: int = 20_000
"""Раз в столько попыток майнер спрашивает should_stop."""


def mine(block: BlockInterface,
         should_stop: Callable[[], bool] = lambda: False) -> BlockInterface | None:
    """Подбирает nonce для шаблона блока.

    Перебираются nonce = текущий nonce заголовка, +1, +2, ...
    (до 2^64 - 1); для каждого считается хэш заголовка (block.hash
    с этим nonce) и сравнивается: int(хэш) <= int(target).
    Найденный nonce записывается в заголовок блока.

    Ускорение: канонический JSON заголовка режется на части "до
    nonce" и "после nonce", и на каждой попытке склеиваются три
    кусочка вместо полной сериализации. Хэш получается ровно тот
    же, что у block.hash.

    Аргументы:
        block: шаблон блока (BlockchainInterface.build_template).
        should_stop: вызывается каждые CHECK_EVERY попыток;
            True - прекратить перебор (например, пришёл
            чужой блок и шаблон устарел). Тогда в заголовок
            записывается следующий непроверенный nonce, чтобы
            перебор можно было продолжить.

    Возвращает:
        BlockInterface | None: этот же блок с найденным nonce
        или None, если перебор остановлен.

    Исключения:
        ValidationError: перебраны все nonce до 2^64 - 1.
    """
    text = canonical(block.header.to_dict() | {"nonce": 0})
    marker = '"nonce":0'
    cut = text.index(marker)
    prefix = text[:cut + len('"nonce":')].encode()
    suffix = text[cut + len(marker):].encode()
    target = int(block.header.target, 16)
    sha256 = hashlib.sha256
    nonce = block.header.nonce
    while nonce < 2 ** 64:
        end = min(nonce + CHECK_EVERY, 2 ** 64)
        for candidate in range(nonce, end):
            if int.from_bytes(sha256(prefix + str(candidate).encode() + suffix).digest(), "big") <= target:
                block.header.nonce = candidate
                return block
        nonce = end
        if nonce < 2 ** 64 and should_stop():
            block.header.nonce = nonce
            return None
    raise ValidationError("Допустимые значения nonce исчерпаны")
