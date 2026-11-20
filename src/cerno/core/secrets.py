# SPDX-License-Identifier: AGPL-3.0-or-later
"""Encryption at rest for keys entered in the app (MD-7).

Values are encrypted with Fernet (AES-128-CBC + HMAC-SHA256) and stored in
`cerno.sqlite`. The encryption key itself lives in the OS keychain via `keyring`
(Keychain, Credential Manager, Secret Service) or, when no keychain is usable
(containers, headless Linux), in `<data_dir>/secret.key` with 0600 permissions.

A key file, once created, always wins, so a data directory that started without a
keychain keeps working when one appears later.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from dataclasses import dataclass
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken

from cerno.core.paths import DataDir

log = logging.getLogger(__name__)
KEYRING_SERVICE = "cerno"
KEY_FILE = "secret.key"


class SecretsUnavailableError(RuntimeError):
    """Stored values can't be decrypted (the encryption key changed or was lost)."""


def _keyring_account(data_dir: DataDir) -> str:
    # One key per data directory, so separate installs don't overwrite each other.
    return f"master-key:{data_dir.root.resolve()}"


def _from_keyring(account: str) -> str | None:
    try:
        import keyring  # lazy: optional at runtime, slow to import

        return keyring.get_password(KEYRING_SERVICE, account)
    except Exception as exc:  # no backend, locked keychain, D-Bus missing, ...
        log.info("OS keychain unavailable (%s); using the key file", type(exc).__name__)
        return None


def _to_keyring(account: str, key: str) -> bool:
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, account, key)
        return keyring.get_password(KEYRING_SERVICE, account) == key
    except Exception as exc:
        log.info("Could not store the key in the OS keychain (%s)", type(exc).__name__)
        return False


def _write_key_file(path: os.PathLike[str], key: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(key)
    with contextlib.suppress(OSError):  # Windows ignores POSIX modes; ACLs already per-user
        os.chmod(path, 0o600)


@dataclass(frozen=True, slots=True)
class SecretBox:
    fernet: Fernet
    source: Literal["keyring", "file"]

    @classmethod
    def open(cls, data_dir: DataDir, *, use_keyring: bool = True) -> SecretBox:
        path = data_dir.root / KEY_FILE
        if path.is_file():
            return cls(Fernet(path.read_text(encoding="ascii").strip()), "file")
        account = _keyring_account(data_dir)
        if use_keyring and (stored := _from_keyring(account)):
            return cls(Fernet(stored), "keyring")
        key = Fernet.generate_key().decode("ascii")
        if use_keyring and _to_keyring(account, key):
            return cls(Fernet(key), "keyring")
        data_dir.root.mkdir(parents=True, exist_ok=True)
        _write_key_file(path, key)
        return cls(Fernet(key), "file")

    def encrypt(self, values: dict[str, str]) -> bytes:
        return self.fernet.encrypt(json.dumps(values, sort_keys=True).encode("utf-8"))

    def decrypt(self, blob: bytes) -> dict[str, str]:
        try:
            data = json.loads(self.fernet.decrypt(blob))
        except (InvalidToken, ValueError):
            raise SecretsUnavailableError(
                "Saved keys can't be decrypted on this machine; enter them again"
            ) from None
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
