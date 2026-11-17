"""Proof-of-Work: подбор nonce для заголовка блока."""
from __future__ import annotations
from collections.abc import Iterator
from threading import Event
from .block import Block


def mine(block: Block, stop_event: Event, batch_size: int = 10_000) -> Iterator[tuple[int | None, int]]:
    """Ищет nonce и выдаёт прогресс пакетами (found_nonce, attempts).

    На успехе возвращает nonce и число проверенных попыток в пакете.
    При остановке выдаёт (None, attempts), после чего завершается.
    """
    attempts = 0
    nonce = 0
    while nonce < 2**64:
        if stop_event.is_set():
            yield None, attempts
            return
        block.header.nonce = nonce
        attempts += 1
        if block.header.check_pow():
            yield nonce, attempts
            return
        nonce += 1
        if attempts >= batch_size:
            yield None, attempts
            attempts = 0
    yield None, attempts
