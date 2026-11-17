"""Небольшой HTTP-клиент для проверки совместимости соседнего узла."""
from __future__ import annotations
import requests
from interfaces.external_api_interface import normalize_url, TIMEOUT
from interfaces.serialization import ValidationError, parse_json

class PeerClient:
    def __init__(self, url: str):
        self.url = normalize_url(url)

    def info(self) -> dict:
        response = requests.get(self.url + "/info", timeout=TIMEOUT)
        response.raise_for_status()
        return parse_json(response.content)

    def is_compatible(self, network: str, genesis_hash: str) -> bool:
        data = self.info()
        return data.get("network") == network and data.get("genesis") == genesis_hash

    def get_headers(self, locator: list[str], limit: int = 500) -> list[dict]:
        response = requests.get(self.url + "/headers", params={"locator": ",".join(locator), "limit": limit}, timeout=TIMEOUT)
        response.raise_for_status()
        return parse_json(response.content).get("headers", [])

    def get_block(self, block_hash: str) -> dict:
        response = requests.get(self.url + "/block/" + block_hash, timeout=TIMEOUT)
        response.raise_for_status()
        return parse_json(response.content)["block"]
