"""Пользовательский кошелёк и сбор подписанных UTXO-транзакций."""
from __future__ import annotations
from .crypto import KeyPair, normalize_address
from interfaces.wallet_interface import WalletInterface, KEY_FILE_HEADER, MAX_KEY_FILE_SIZE
from interfaces.mnemonic import key_to_words, words_to_key
from interfaces.transaction_interface import check_data
from interfaces.serialization import ValidationError
from .transaction import Transaction, TxInput, TxOutput

DEFAULT_FEE = 10_000  # 0.0001 KC

class Wallet(WalletInterface):
    def __init__(self, keys: KeyPair):
        self.keys = keys

    @classmethod
    def create(cls) -> "Wallet":
        return cls(KeyPair.generate())

    @classmethod
    def from_secret(cls, secret: str) -> "Wallet":
        return cls(KeyPair.from_secret(secret))

    @classmethod
    def from_key_file(cls, text: str) -> "Wallet":
        if not isinstance(text, str) or len(text) > MAX_KEY_FILE_SIZE:
            raise ValidationError("Файл ключа слишком большой или имеет неверный формат")
        fields: dict[str, str] = {}
        bare: list[str] = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
            else:
                bare.append(line)
        secret = fields.get("secret")
        if not secret and len(bare) == 1 and len(bare[0]) == 74:
            secret = bare[0]
        if not secret:
            raise ValidationError("В файле не найдено поле secret")
        wallet = cls.from_secret(secret)
        if fields.get("address") and fields["address"].lower() != wallet.address:
            raise ValidationError("Адрес в файле не соответствует секретному ключу")
        return wallet

    @classmethod
    def from_mnemonic(cls, text: str) -> "Wallet":
        key_hex = words_to_key(text)
        from interfaces.crypto_interface import wrap
        return cls.from_secret(wrap("80", key_hex))

    @property
    def address(self) -> str:
        return self.keys.address

    def recovery_phrase(self) -> str:
        return " ".join(key_to_words(self.keys._private_hex))

    def key_file(self) -> dict[str, str]:
        filename = f"knowledgecoin-{self.address[2:12]}.key"
        content = (
            f"{KEY_FILE_HEADER}\n"
            "# Кто владеет этим файлом, тот владеет монетами. Не передавайте его никому.\n"
            "# Если потеряете файл, секрет и фразу восстановления — доступ к монетам будет утрачен.\n"
            f"address: {self.address}\n"
            f"secret: {self.keys.secret}\n"
        )
        return {"file_name": filename, "file_text": content}

    def build_transaction(self, coins, to_address, amount, fee=None, data="") -> Transaction:
        to_address = normalize_address(to_address)
        if type(amount) is not int or amount <= 0:
            raise ValidationError("Сумма перевода должна быть положительным целым числом")
        if fee is None:
            fee = DEFAULT_FEE
        if type(fee) is not int or fee < 0:
            raise ValidationError("Комиссия должна быть неотрицательным целым числом")
        check_data(data)
        selected = []
        total = 0
        for txid, vout, value in sorted(coins, key=lambda row: row[2], reverse=True):
            if type(value) is not int or value <= 0:
                raise ValidationError("В списке доступных монет обнаружена неверная сумма")
            selected.append((txid, vout, value))
            total += value
            if total >= amount + fee:
                break
        if total < amount + fee:
            raise ValidationError("Недостаточно доступных средств с учётом комиссии")
        outputs = [TxOutput(to_address, amount)]
        change = total - amount - fee
        if change:
            outputs.append(TxOutput(self.address, change))
        tx = Transaction(
            inputs=[TxInput(txid, vout, "") for txid, vout, _ in selected],
            outputs=outputs, data=data,
        )
        return tx.sign(self.keys)
