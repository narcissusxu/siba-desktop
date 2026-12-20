"""Windows DPAPI protection for AI credentials. Plain keys never reach SQLite."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import os
from ctypes import wintypes

_PREFIX = "dpapi1:"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _entropy() -> bytes:
    return hashlib.sha256(b"SibaNewsDesk::AIKey::v1").digest()


def encrypt_secret(plain: str | None) -> str:
    if not plain:
        return ""
    if os.name != "nt":
        # Development fallback (the product target is Windows). Not offered in UI.
        return "dev1:" + base64.b64encode(plain.encode("utf-8")).decode("ascii")
    raw = plain.encode("utf-8")
    data_in, keep1 = _blob(raw)
    ent, keep2 = _blob(_entropy())
    data_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptProtectData(ctypes.byref(data_in), "SibaNewsDesk AI Key", ctypes.byref(ent), None, None, 0x01, ctypes.byref(data_out))
    if not ok:
        raise OSError("Windows DPAPI 加密失败")
    try:
        encrypted = ctypes.string_at(data_out.pbData, data_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(data_out.pbData)
    return _PREFIX + base64.b64encode(encrypted).decode("ascii")


def decrypt_secret(token: str | None) -> str:
    if not token:
        return ""
    if token.startswith("dev1:"):
        try:
            return base64.b64decode(token[5:]).decode("utf-8")
        except Exception:
            return ""
    if not token.startswith(_PREFIX) or os.name != "nt":
        return ""
    try:
        encrypted = base64.b64decode(token[len(_PREFIX):])
        data_in, keep1 = _blob(encrypted)
        ent, keep2 = _blob(_entropy())
        data_out = _DataBlob()
        ok = ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(ent), None, None, 0x01, ctypes.byref(data_out))
        if not ok:
            return ""
        try:
            plain = ctypes.string_at(data_out.pbData, data_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(data_out.pbData)
        return plain.decode("utf-8")
    except Exception:
        return ""


def is_encrypted(token: str | None) -> bool:
    return bool(token and (token.startswith(_PREFIX) or token.startswith("dev1:")))
