"""Дерево Меркла: общий алгоритм из спецификации."""
from interfaces.merkle import merkle_root, merkle_proof, verify_merkle_proof

__all__ = ["merkle_root", "merkle_proof", "verify_merkle_proof"]
