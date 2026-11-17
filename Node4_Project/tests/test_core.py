from __future__ import annotations

from tempfile import TemporaryDirectory

import pytest

from interfaces.blockchain_interface import BlockchainInterface
from interfaces.block_header_interface import BlockHeaderInterface
from interfaces.block_interface import BlockInterface
from interfaces.crypto_interface import KeyPairInterface, verify, ORDER
from interfaces.serialization import ValidationError
from ecdsa.util import sigdecode_string
from interfaces.headers_interface import HeaderChainInterface
from interfaces.merkle import merkle_proof, merkle_root, verify_merkle_proof
from interfaces.storage_interface import BlockStoreInterface
from interfaces.transaction_interface import TransactionInterface
from interfaces.wallet_interface import WalletInterface
from knowledgecoin.block import Block
from knowledgecoin.block_header import BlockHeader
from knowledgecoin.blockchain import Blockchain, make_genesis
from knowledgecoin.crypto import KeyPair
from knowledgecoin.headers import HeaderChain
from knowledgecoin.params import DEMO, Params
from knowledgecoin.storage import BlockStore
from knowledgecoin.transaction import Transaction, TxInput, TxOutput
from knowledgecoin.wallet import Wallet


def fast_params() -> Params:
    """Изолированная тестовая сеть с практически мгновенным Proof-of-Work."""
    return Params(
        name="knowledgecoin-test",
        block_time=1,
        coinbase_maturity=1,
        initial_target=2**256 - 1,
        max_future=10**9,
        retarget_interval=1000,
        max_retarget_factor=4,
        median_span=11,
        max_block_bytes=1_000_000,
    )


def make_child(parent: Block, height: int, miner: Wallet, params: Params, data: str) -> Block:
    coinbase = Transaction.coinbase(
        height,
        [TxOutput(miner.address, params.block_reward(height))],
        data,
    )
    root = merkle_root([coinbase.txid])
    header = BlockHeader(
        version=1,
        index=height,
        prev_hash=parent.hash,
        merkle_root=root,
        timestamp=params.genesis_timestamp + height,
        target=f"{params.initial_target:064x}",
        nonce=0,
    )
    block = Block(header, [coinbase])
    assert block.header.check_pow()
    return block


def test_spec_classes_implement_all_abstract_methods():
    implementations = [
        (BlockHeader, BlockHeaderInterface),
        (Transaction, TransactionInterface),
        (Block, BlockInterface),
        (KeyPair, KeyPairInterface),
        (Wallet, WalletInterface),
        (Blockchain, BlockchainInterface),
        (BlockStore, BlockStoreInterface),
        (HeaderChain, HeaderChainInterface),
    ]
    for implementation, _interface in implementations:
        assert not implementation.__abstractmethods__


def test_genesis_matches_demo_network_control_hash():
    genesis = make_genesis(DEMO)
    assert genesis.hash == "76984dea9384549d41978b7370127b0d29ae88c8d9d6f7b5075a798dc79f6de7"
    assert genesis.index == 0
    assert genesis.header.prev_hash == "0" * 64


def test_data_models_and_wallet_round_trip():
    key = KeyPair("0" * 63 + "1")
    assert key.address == "4b0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798a4e0452c"
    signature = key.sign("6dca8650249a1d89bbe9122b4b12f7b34bc697fc98b6be6b9a23cc6414027b36")
    _r, s = sigdecode_string(bytes.fromhex(signature), ORDER)
    assert s <= ORDER // 2  # low-S
    assert verify(key.address, "6dca8650249a1d89bbe9122b4b12f7b34bc697fc98b6be6b9a23cc6414027b36", signature)

    wallet = Wallet.create()
    assert Wallet.from_secret(wallet.keys.secret).address == wallet.address
    assert Wallet.from_mnemonic(wallet.recovery_phrase()).address == wallet.address
    assert Wallet.from_key_file(wallet.key_file()["file_text"]).address == wallet.address

    params = fast_params()
    genesis = make_genesis(params)
    block = make_child(genesis, 1, wallet, params, "round-trip")
    restored = Block.from_dict(block.to_dict())
    assert restored.hash == block.hash
    assert TxInput.from_dict(block.transactions[0].inputs[0].to_dict()) == block.transactions[0].inputs[0]
    assert TxOutput.from_dict(block.transactions[0].outputs[0].to_dict()) == block.transactions[0].outputs[0]
    malformed_header = block.header.to_dict() | {"unexpected": 1}
    with pytest.raises(ValidationError):
        BlockHeader.from_dict(malformed_header)
    assert restored.header.to_dict() == block.header.to_dict()
    assert restored.transactions[0].to_dict() == block.transactions[0].to_dict()


def test_utxo_mempool_block_confirmation_and_disk_reload(tmp_path):
    params = fast_params()
    bc = Blockchain(params, tmp_path, min_relay_fee=1)
    sender, receiver = Wallet.create(), Wallet.create()

    first = bc.build_template(sender.address, "first", now=params.genesis_timestamp + 1)
    assert bc.add_block(first, now=params.genesis_timestamp + 2) == "accepted"
    second = bc.build_template(sender.address, "second", now=params.genesis_timestamp + 2)
    assert bc.add_block(second, now=params.genesis_timestamp + 3) == "accepted"

    coins = [(txid, vout, coin.amount) for txid, vout, coin in bc.coins_of(sender.address)]
    tx = sender.build_transaction(coins, receiver.address, 1000, fee=1, data="payment")
    assert verify(sender.address, tx.sighash(), tx.inputs[0].signature)
    assert bc.add_transaction(tx) == "accepted"
    assert bc.transaction_status(tx.txid)["status"] == "mempool"

    third = bc.build_template(sender.address, "third", now=params.genesis_timestamp + 3)
    assert third.transactions[1].txid == tx.txid
    assert bc.add_block(third, now=params.genesis_timestamp + 4) == "accepted"
    assert bc.transaction_status(tx.txid)["status"] == "confirmed"
    assert bc.balance(receiver.address)["total"] == 1000

    restored = Blockchain(params, tmp_path, min_relay_fee=1)
    assert restored.height == 3
    assert restored.transaction_status(tx.txid)["status"] == "confirmed"


def test_heaviest_chain_reorganization():
    params = fast_params()
    bc = Blockchain(params)
    miner = Wallet.create()
    genesis = bc.tip

    main_block = make_child(genesis, 1, miner, params, "main")
    assert bc.add_block(main_block, now=params.genesis_timestamp + 10) == "accepted"

    side_one = make_child(genesis, 1, miner, params, "side-one")
    assert bc.add_block(side_one, now=params.genesis_timestamp + 10) == "side"
    side_two = make_child(side_one, 2, miner, params, "side-two")
    assert bc.add_block(side_two, now=params.genesis_timestamp + 10) == "accepted"
    assert bc.tip.hash == side_two.hash
    assert bc.height == 2
    assert not bc.in_main_chain(main_block.hash)


def test_header_chain_and_merkle_proofs():
    params = fast_params()
    genesis = make_genesis(params)
    miner = Wallet.create()
    block = make_child(genesis, 1, miner, params, "headers")

    headers = HeaderChain(params, genesis.header)
    assert headers.add(block.header, now=params.genesis_timestamp + 10)
    assert headers.depth(block.hash) == 1
    assert headers.locator()[0] == block.hash

    txids = ["a" * 64, "b" * 64, "c" * 64]
    root = merkle_root(txids)
    for index, txid in enumerate(txids):
        proof = merkle_proof(txids, index)
        assert verify_merkle_proof(txid, index, proof, root)


def test_invalid_orphan_parent_marks_known_descendants_invalid():
    params = fast_params()
    bc = Blockchain(params)
    miner = Wallet.create()
    genesis = bc.tip

    parent = make_child(genesis, 1, miner, params, "parent")
    child = make_child(parent, 2, miner, params, "child")
    assert bc.add_block(child, now=params.genesis_timestamp + 10) == "orphan"

    # Submit a malformed candidate with the same hash as the missing parent.
    # Changing its transaction list makes its Merkle root inconsistent.
    parent.transactions[0].data = "tampered"
    with pytest.raises(ValidationError):
        bc.add_block(parent, now=params.genesis_timestamp + 10)
    assert child.hash not in bc.orphans
    assert child.hash in bc.invalid
