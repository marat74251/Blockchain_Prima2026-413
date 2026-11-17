"""Собственная реализация полного блокчейн-узла KnowledgeCoin.

Правила формата импортируются из specification/interfaces; здесь
реализованы состояние цепочки, UTXO, mempool, проверка блоков и reorg.
"""
from __future__ import annotations
from dataclasses import dataclass
from collections import defaultdict
from functools import cmp_to_key
import time
from .params import Params, VERSION
from .serialization import ValidationError, canonical
from interfaces.blockchain_interface import BlockchainInterface, CoinInterface
from interfaces.blockchain_interface import MAX_ORPHANS, MAX_MEMPOOL
from interfaces.block_header_interface import target_hex
from interfaces.headers_interface import check_header, FutureBlockError, median_time_past, next_target, build_locator
from interfaces.transaction_interface import NULL_TXID, check_data, check_transaction_dict, MAX_AMOUNT
from interfaces.spending_interface import check_spend
from .block_header import BlockHeader
from .transaction import Transaction, TxOutput
from .block import Block
from .storage import BlockStore
from .spending import SpendContext
from .merkle import merkle_root

@dataclass(frozen=True)
class Coin(CoinInterface):
    output: TxOutput
    height: int
    coinbase: bool


def make_genesis(params: Params) -> Block:
    """Создаёт идентичный для всех узлов генезис-блок заданной сети."""
    coinbase = Transaction.coinbase(0, [], params.genesis_message)
    header = BlockHeader(
        version=VERSION, index=0, prev_hash="0" * 64,
        merkle_root=coinbase.txid, timestamp=params.genesis_timestamp,
        target=target_hex(params.initial_target), nonce=0,
    )
    return Block(header, [coinbase])

class Blockchain(BlockchainInterface):
    def __init__(self, params: Params, data_dir=None, min_relay_fee: int = 10_000):
        self.params = params
        self.chain: list[Block] = []
        self.mempool: list[Transaction] = []
        self.blocks: dict[str, Block] = {}
        self.chainwork: dict[str, int] = {}
        self.orphans: dict[str, Block] = {}
        self.adopted_orphans: list[Block] = []
        self.invalid: set[str] = set()
        self.utxo: dict[tuple[str, int], Coin] = {}
        self.undo: dict[str, list[tuple[tuple[str, int], Coin]]] = {}
        self.tx_index: dict[str, tuple[str, int]] = {}
        self.address_txs: dict[str, list[str]] = defaultdict(list)
        self.store = BlockStore(data_dir) if data_dir is not None else None
        self.min_relay_fee = min_relay_fee
        genesis = make_genesis(params)
        if self.store is None:
            self._set_genesis(genesis)
        else:
            disk_blocks = self.store.read_blocks()
            for disk_block in disk_blocks:
                if disk_block.index == 0 and disk_block.hash != genesis.hash:
                    raise ValidationError("Папка данных содержит генезис другой сети")
            self._set_genesis(genesis)
            self.store.save_block(genesis)
            for saved in disk_blocks:
                if saved.hash == genesis.hash:
                    continue
                try:
                    self.add_block(saved)
                except FutureBlockError:
                    # Временный отказ из-за часов: файл оставляем до следующего запуска.
                    continue
                except ValidationError:
                    self.store.delete_block(saved.hash)
            for tx in self.store.read_mempool():
                try:
                    self.add_transaction(tx)
                except ValidationError:
                    continue

    def _set_genesis(self, genesis: Block) -> None:
        self.chain = [genesis]
        self.blocks = {genesis.hash: genesis}
        self.chainwork = {genesis.hash: genesis.header.work}
        self.undo = {genesis.hash: []}

    @property
    def tip(self) -> Block:
        return self.chain[-1]

    @property
    def height(self) -> int:
        return self.tip.index

    def in_main_chain(self, block_hash: str) -> bool:
        block = self.blocks.get(block_hash)
        return bool(block and block.index < len(self.chain) and self.chain[block.index].hash == block_hash)

    def depth(self, block_hash: str) -> int:
        return self.height - self.blocks[block_hash].index + 1 if self.in_main_chain(block_hash) else 0

    def coins_of(self, address: str) -> list[tuple[str, int, Coin]]:
        return [(txid, vout, coin) for (txid, vout), coin in self.utxo.items() if coin.address == address]

    def balance(self, address: str) -> dict:
        coins = [coin for _, _, coin in self.coins_of(address)]
        total = sum(c.amount for c in coins)
        spendable = sum(c.amount for c in coins if not c.coinbase or self.height + 1 - c.height >= self.params.coinbase_maturity)
        incoming = sum(o.amount for tx in self.mempool for o in tx.outputs if o.address == address)
        return {"total": total, "spendable": spendable, "incoming": incoming}

    def find_transaction(self, txid: str):
        location = self.tx_index.get(txid)
        if location is None:
            return None
        block_hash, position = location
        return self.blocks[block_hash], position

    def transaction_status(self, txid: str):
        found = self.find_transaction(txid)
        if found:
            block, position = found
            tx = block.transactions[position]
            return {"status": "confirmed", "transaction": tx.info(), "block_hash": block.hash,
                    "block_index": block.index, "confirmations": self.depth(block.hash)}
        for tx in self.mempool:
            if tx.txid == txid:
                return {"status": "mempool", "transaction": tx.info(), "fee": self.fee_of(tx)}
        return None

    def fee_of(self, tx: Transaction) -> int:
        total_in = 0
        for item in tx.inputs:
            key = (item.txid, item.vout)
            coin = self.utxo.get(key)
            if coin is None:
                prev = self.find_transaction(item.txid)
                if prev is None:
                    return 0
                parent_tx = prev[0].transactions[prev[1]]
                if item.vout >= len(parent_tx.outputs):
                    return 0
                total_in += parent_tx.outputs[item.vout].amount
            else:
                total_in += coin.amount
        return max(0, total_in - tx.total_out)

    def _check_inputs_on_state(self, tx: Transaction, height: int, spent: set,
                               state: dict[tuple[str, int], Coin]) -> int:
        check_transaction_dict(tx.to_dict())
        if tx.is_coinbase:
            raise ValidationError("Coinbase не может использоваться как обычная транзакция")
        total_in = 0
        digest = tx.sighash()
        for index, item in enumerate(tx.inputs):
            key = (item.txid, item.vout)
            if key in spent:
                raise ValidationError("Выход уже потрачен в этой цепочке или транзакции")
            coin = state.get(key)
            if coin is None:
                raise ValidationError(f"Вход {index}: указанный UTXO не найден")
            if coin.coinbase and height - coin.height < self.params.coinbase_maturity:
                raise ValidationError(f"Вход {index}: награда coinbase ещё не созрела")
            check_spend(SpendContext(tx, index, coin.output, height, digest))
            spent.add(key)
            total_in += coin.amount
        if total_in < tx.total_out:
            raise ValidationError("Сумма выходов превышает сумму входов")
        return total_in - tx.total_out

    def _check_inputs(self, tx: Transaction, height: int, spent: set) -> int:
        return self._check_inputs_on_state(tx, height, spent, self.utxo)

    def add_transaction(self, tx: Transaction) -> str:
        txid = tx.txid
        if txid in self.tx_index or any(existing.txid == txid for existing in self.mempool):
            return "known"
        if tx.is_coinbase:
            raise ValidationError("Coinbase нельзя отправлять в mempool")
        if len(self.mempool) >= MAX_MEMPOOL:
            raise ValidationError("Очередь транзакций заполнена")
        spent = {(i.txid, i.vout) for queued in self.mempool for i in queued.inputs}
        fee = self._check_inputs(tx, self.height + 1, spent)
        if fee < self.min_relay_fee:
            raise ValidationError("Комиссия ниже минимальной комиссии узла")
        self.mempool.append(tx)
        if self.store:
            self.store.save_mempool(self.mempool)
        return "accepted"

    def _fixed_block_reserve(self) -> int:
        """Консервативный размер заголовка и coinbase по правилам спецификации."""
        worst_coinbase = {
            "version": VERSION,
            "inputs": [{"txid": "0" * 64, "vout": 2**32 - 1, "signature": ""}],
            "outputs": [{"address": "f" * 76, "amount": MAX_AMOUNT}],
            # Один символ вне BMP занимает 12 ASCII-символов в canonical JSON.
            "data": "😀" * 100,
        }
        worst_header = {
            "version": VERSION, "index": 2**32 - 1, "prev_hash": "f" * 64,
            "merkle_root": "f" * 64, "timestamp": 2**40 - 1,
            "target": "f" * 64, "nonce": 2**64 - 1,
        }
        return len(canonical({"header": worst_header, "transactions": [worst_coinbase]}))

    def select_transactions(self) -> list[Transaction]:
        scored = [(tx, self.fee_of(tx), tx.size()) for tx in self.mempool]

        def compare(left, right):
            # Сравниваем fee/size без float, чтобы не терять точность.
            left_fee, left_size = left[1], max(1, left[2])
            right_fee, right_size = right[1], max(1, right[2])
            a, b = left_fee * right_size, right_fee * left_size
            if a != b:
                return -1 if a > b else 1
            if left_fee != right_fee:
                return -1 if left_fee > right_fee else 1
            return (left[0].txid > right[0].txid) - (left[0].txid < right[0].txid)

        scored.sort(key=cmp_to_key(compare))
        chosen: list[Transaction] = []
        spent: set[tuple[str, int]] = set()
        used = self._fixed_block_reserve()
        for tx, _fee, tx_size in scored:
            try:
                self._check_inputs(tx, self.height + 1, spent.copy())
            except ValidationError:
                continue
            if used + tx_size + 1 > self.params.max_block_bytes:
                continue
            chosen.append(tx)
            used += tx_size + 1
            for item in tx.inputs:
                spent.add((item.txid, item.vout))
        return chosen

    def build_template(self, miner_address: str, data: str = "", now: int | None = None) -> Block:
        from interfaces.crypto_interface import normalize_address
        miner_address = normalize_address(miner_address)
        check_data(data)
        now = int(time.time()) if now is None else now
        height = self.height + 1
        chosen = self.select_transactions()
        fees = sum(self.fee_of(tx) for tx in chosen)
        reward_with_fees = self.params.block_reward(height) + fees
        if reward_with_fees > MAX_AMOUNT:
            raise ValidationError("Сумма награды и комиссий превышает допустимый предел")
        coinbase = Transaction.coinbase(height, [TxOutput(miner_address, reward_with_fees)], data)
        transactions = [coinbase, *chosen]
        median = median_time_past(self.params, lambda h: self.blocks[h].header, self.tip.hash)
        timestamp = max(now, median + 1)
        target = next_target(self.params, lambda h: self.blocks[h].header, self.tip.hash)
        header = BlockHeader(VERSION, height, self.tip.hash,
                             merkle_root([tx.txid for tx in transactions]),
                             timestamp, f"{target:064x}", 0)
        template = Block(header, transactions)
        if template.size() > self.params.max_block_bytes:
            raise ValidationError("Шаблон превышает максимальный размер блока")
        return template

    def locator(self) -> list[str]:
        return build_locator(lambda h: self.chain[h].hash, self.height)

    def headers_after(self, locator: list[str], limit: int = 500) -> list[dict]:
        start = 0
        for block_hash in locator:
            if self.in_main_chain(block_hash):
                start = self.blocks[block_hash].index + 1
                break
        return [block.header.to_dict() for block in self.chain[start:start + limit]]

    def chain_report(self) -> list[dict]:
        report = []
        for index, block in enumerate(self.chain):
            previous_ok = index == 0 or block.header.prev_hash == self.chain[index - 1].hash
            report.append({"index": block.index, "hash": block.hash,
                           "link_ok": previous_ok,
                           "pow_ok": index == 0 or block.header.check_pow(),
                           "merkle_ok": block.compute_merkle_root() == block.header.merkle_root})
        return report

    def _state_for_parent(self, parent_hash: str) -> dict[tuple[str, int], Coin]:
        path: list[Block] = []
        cursor = self.blocks[parent_hash]
        while cursor.index > 0:
            path.append(cursor)
            cursor = self.blocks[cursor.header.prev_hash]
        state: dict[tuple[str, int], Coin] = {}
        for block in reversed(path):
            for tx in block.transactions:
                if not tx.is_coinbase:
                    for item in tx.inputs:
                        state.pop((item.txid, item.vout), None)
                for vout, output in enumerate(tx.outputs):
                    state[(tx.txid, vout)] = Coin(output, block.index, tx.is_coinbase)
        return state

    def _validate_block_transactions(self, block: Block, parent_state: dict[tuple[str, int], Coin]) -> None:
        height = block.index
        spent: set[tuple[str, int]] = set()
        fees = 0
        # Важное правило: каждый вход проверяется относительно состояния ПОСЛЕ родителя,
        # поэтому транзакции внутри одного блока не могут тратить выходы друг друга.
        for tx in block.transactions[1:]:
            fees += self._check_inputs_on_state(tx, height, spent, parent_state)
        max_coinbase = self.params.block_reward(height) + fees
        if block.transactions[0].total_out > max_coinbase:
            raise ValidationError("Награда coinbase превышает награду блока и комиссии")

    def _branch_path(self, tip_hash: str) -> list[Block]:
        path = []
        cursor = self.blocks[tip_hash]
        while cursor.index > 0:
            path.append(cursor)
            cursor = self.blocks[cursor.header.prev_hash]
        return [cursor, *reversed(path)]

    def _rebuild_main_state(self, tip_hash: str, old_chain: list[Block], old_mempool: list[Transaction]) -> list[Transaction]:
        new_chain = self._branch_path(tip_hash)
        new_hashes = {block.hash for block in new_chain}
        detached = [tx for old_block in old_chain if old_block.hash not in new_hashes
                    for tx in old_block.transactions if not tx.is_coinbase]
        self.chain = new_chain
        self.utxo = {}
        self.undo = {}
        self.tx_index = {}
        self.address_txs = defaultdict(list)
        for block in self.chain:
            spent_rows = []
            for tx_position, tx in enumerate(block.transactions):
                involved_addresses = {output.address for output in tx.outputs}
                if not tx.is_coinbase:
                    for item in tx.inputs:
                        key = (item.txid, item.vout)
                        coin = self.utxo.pop(key, None)
                        if coin is not None:
                            spent_rows.append((key, coin))
                            involved_addresses.add(coin.address)
                for output_index, output in enumerate(tx.outputs):
                    self.utxo[(tx.txid, output_index)] = Coin(output, block.index, tx.is_coinbase)
                for address in involved_addresses:
                    self.address_txs[address].append(tx.txid)
                self.tx_index[tx.txid] = (block.hash, tx_position)
            self.undo[block.hash] = spent_rows
        # Транзакции из отсоединённых блоков возвращаются в очередь, затем прежняя очередь.
        self.mempool = []
        requeued = detached + old_mempool
        for tx in requeued:
            try:
                self.add_transaction(tx)
            except ValidationError:
                continue
        if self.store:
            self.store.save_mempool(self.mempool)
        return detached

    def _discard_orphan_descendants(self, parent_hash: str) -> None:
        """Удаляет отложенных потомков блока, признанного невалидным."""
        queue = [parent_hash]
        while queue:
            current = queue.pop()
            for child_hash, child in list(self.orphans.items()):
                if child.header.prev_hash == current:
                    self.orphans.pop(child_hash, None)
                    self.invalid.add(child_hash)
                    queue.append(child_hash)

    def add_block(self, block: Block, now: int | None = None) -> str:
        block_hash = block.hash
        if block.index == 0 and block_hash != self.chain[0].hash:
            self.invalid.add(block_hash)
            raise ValidationError("В сети уже определён другой Genesis block")
        if block_hash in self.blocks or block_hash in self.orphans:
            return "known"
        if block_hash in self.invalid or block.header.prev_hash in self.invalid:
            self.invalid.add(block_hash)
            self._discard_orphan_descendants(block_hash)
            raise ValidationError("Блок или его родитель ранее признан невалидным")
        try:
            block.check_structure()
            if block.size() > self.params.max_block_bytes:
                raise ValidationError("Размер блока превышает лимит сети")
        except ValidationError:
            self.invalid.add(block_hash)
            self._discard_orphan_descendants(block_hash)
            if self.store:
                self.store.delete_block(block_hash)
            raise
        parent = self.blocks.get(block.header.prev_hash)
        if parent is None:
            if block.header.target_int > self.params.max_target or not block.header.check_pow():
                self.invalid.add(block_hash)
                self._discard_orphan_descendants(block_hash)
                raise ValidationError("Сирота имеет недопустимую сложность или Proof-of-Work")
            self.orphans[block_hash] = block
            if len(self.orphans) > MAX_ORPHANS:
                self.orphans.pop(next(iter(self.orphans)))
            return "orphan"
        try:
            check_header(self.params, lambda h: self.blocks[h].header, block.header, now)
            parent_state = self._state_for_parent(parent.hash)
            self._validate_block_transactions(block, parent_state)
        except FutureBlockError:
            raise
        except ValidationError:
            self.invalid.add(block_hash)
            self._discard_orphan_descendants(block_hash)
            if self.store:
                self.store.delete_block(block_hash)
            raise
        self.blocks[block_hash] = block
        self.chainwork[block_hash] = self.chainwork[parent.hash] + block.header.work
        if self.store:
            self.store.save_block(block)
        status = "side"
        if self.chainwork[block_hash] > self.chainwork[self.tip.hash]:
            old_chain = list(self.chain)
            old_mempool = list(self.mempool)
            self._rebuild_main_state(block_hash, old_chain, old_mempool)
            status = "accepted"
        # Пришедший родитель мог разблокировать ранее полученные блоки-сироты.
        children = [h for h, child in list(self.orphans.items()) if child.header.prev_hash == block_hash]
        for child_hash in children:
            child = self.orphans.pop(child_hash)
            try:
                child_status = self.add_block(child, now)
                if child_status in ("accepted", "side"):
                    self.adopted_orphans.append(child)
            except (ValidationError, FutureBlockError):
                continue
        return status
