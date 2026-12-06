"""Лёгкий кошелёк: проверяет заголовки и доказательства Меркла самостоятельно."""
from __future__ import annotations
import requests
from .headers import HeaderChain
from .blockchain import make_genesis
from .block_header import BlockHeader
from .transaction import Transaction
from interfaces.merkle import verify_merkle_proof
from interfaces.serialization import ValidationError, parse_json
from interfaces.crypto_interface import normalize_address
from interfaces.external_api_interface import normalize_url, TIMEOUT

class LightWallet:
    def __init__(self, params, wallet=None):
        self.params = params
        self.wallet = wallet
        self.headers = HeaderChain(params, make_genesis(params).header)

    def add_headers(self, rows: list[dict], now: int | None = None) -> int:
        added = 0
        for row in rows:
            header = BlockHeader.from_dict(row)
            if self.headers.add(header, now):
                added += 1
        return added

    def verify_utxo(self, item: dict, address: str | None = None) -> dict:
        tx = Transaction.from_dict(item["tx"])
        block_hash = item["block_hash"]
        tx_index = item["tx_index"]
        proof = item["merkle_proof"]
        header = self.headers.headers.get(block_hash)
        if header is None or self.headers.depth(block_hash) == 0:
            raise ValidationError("Заголовок блока отсутствует в основной цепи кошелька")
        if not verify_merkle_proof(tx.txid, tx_index, proof, header.merkle_root):
            raise ValidationError("Доказательство Меркла не совпадает с корнем заголовка")
        vout = item.get("vout")
        if vout is not None and (type(vout) is not int or not 0 <= vout < len(tx.outputs)):
            raise ValidationError("Неверный номер выхода UTXO")
        if address is not None:
            address = normalize_address(address)
            if vout is None or tx.outputs[vout].address != address:
                raise ValidationError("Выход не принадлежит указанному адресу")
        return {"txid": tx.txid, "block_hash": block_hash, "tx_index": tx_index,
                "vout": vout, "verified": True}

    def sync_headers(self, peer_url: str) -> int:
        peer_url = normalize_url(peer_url)
        params = {"locator": ",".join(self.headers.locator()), "limit": 500}
        response = requests.get(peer_url + "/headers", params=params, timeout=TIMEOUT)
        response.raise_for_status()
        payload = parse_json(response.content)
        if not isinstance(payload, dict) or not isinstance(payload.get("headers"), list):
            raise ValidationError("Сосед вернул неверный список заголовков")
        return self.add_headers(payload["headers"])
