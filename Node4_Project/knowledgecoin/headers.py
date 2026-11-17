"""Проверка и хранение дерева заголовков для лёгкого кошелька."""
from __future__ import annotations
from interfaces.headers_interface import HeaderChainInterface, check_header, build_locator
from interfaces.headers_interface import FutureBlockError, median_time_past, next_target
from interfaces.serialization import ValidationError

class HeaderChain(HeaderChainInterface):
    def __init__(self, params, genesis):
        self.params = params
        self.headers = {genesis.hash: genesis}
        self.chainwork = {genesis.hash: genesis.work}
        self.main = [genesis.hash]

    @property
    def tip(self):
        return self.headers[self.main[-1]]

    def add(self, header, now=None) -> bool:
        if header.hash in self.headers:
            return False
        parent = self.headers.get(header.prev_hash)
        if parent is None:
            raise ValidationError("Родитель заголовка неизвестен")
        check_header(self.params, lambda h: self.headers[h], header, now)
        self.headers[header.hash] = header
        self.chainwork[header.hash] = self.chainwork[parent.hash] + header.work
        if self.chainwork[header.hash] > self.chainwork[self.main[-1]]:
            branch = []
            cursor = header
            main_set = set(self.main)
            while cursor.hash not in main_set:
                branch.append(cursor.hash)
                cursor = self.headers[cursor.prev_hash]
            ancestor_index = self.main.index(cursor.hash)
            self.main = self.main[:ancestor_index + 1] + list(reversed(branch))
        return True

    def depth(self, block_hash: str) -> int:
        try:
            index = self.main.index(block_hash)
        except ValueError:
            return 0
        return len(self.main) - index

    def locator(self) -> list[str]:
        return build_locator(lambda height: self.main[height], len(self.main) - 1)

__all__ = ["HeaderChain", "FutureBlockError", "median_time_past", "next_target"]
