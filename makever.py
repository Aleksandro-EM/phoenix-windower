#!/usr/bin/env python3
"""Generate patch.ver, the file that tells the FFXI client which version to report.

    python makever.py                read the current version from the Phoenix source
    python makever.py 30261204_0     use a specific version

Writes patch.ver next to this script. Needs Python 3.8+ and nothing else.
"""
import hashlib
import re
import struct
import sys
import urllib.request
from pathlib import Path

VERSION_URL = "https://raw.githubusercontent.com/phoenixffxi/Phoenix/beta/settings/default/login.lua"
VERSION_FORMAT = r"\d{8}_\d+"
OUTPUT = Path(__file__).resolve().parent / "patch.ver"

M64 = (1 << 64) - 1
# Hash of the registry value PlayOnlineUS\Interface\0001, which Switch_Phoenix.bat
# sets to "0", plus 1 (the FFXI product id).
KEY = ord("0") + 1

# Version -> SHA-256 of a patch.ver known to work.
KNOWN_GOOD = {
    "30251101_2": "9015dc086094ae23bcf08a4472b7f49bc2f95c89ec5b19dc94c9d8712373e8cf",  # HorizonXI's own file
    "30261204_0": "5cee9224242f051c909802f3fc82b06b044bcb4e20cea0541b33348cf1df22f4",
}


def swap32(x):
    return (x >> 32) | (x & 0xFFFFFFFF) << 32


def key_schedule(key):
    lo, hi = key & 0xFFFFFFFF, key >> 32
    lo = (lo << 8 | lo >> 24) & 0xFFFFFFFF
    hi = (hi >> 16 | hi << 16) & 0xFFFFFFFF
    k = bytearray(struct.pack("<II", hi, lo))
    k[0] = (k[0] + 0x45) & 0xFF
    for i in range(1, 8):
        k[i] = ((k[i] + k[i - 1] - 0x2C) ^ (k[i - 1] << 2) ^ 0x45) & 0xFF
    keys = [int.from_bytes(k, "little")]
    while len(keys) < 32:
        keys.append(keys[-1] * 5 & M64)
    return keys


def encrypt(data, key=KEY):
    """Encrypt whole 8-byte blocks, then append an encrypted (length, checksum) block."""
    if len(data) % 8:
        raise ValueError("data length must be a multiple of 8")
    keys = key_schedule(key)
    checksum = sum(data[0::8]) + sum(data[4::8])
    data += struct.pack("<II", len(data), checksum)
    out = bytearray()
    for pos in range(0, len(data), 8):
        k = keys[pos // 8 % 32]
        mask = pos | pos << 10 | pos << 20 | pos << 30
        x = swap32(int.from_bytes(data[pos:pos + 8], "little"))
        x = ((x ^ k ^ (mask + 0xA1652347)) + k) & M64
        prev = (pos // 8 ^ 0x45) & 0xFF
        shift = sum(k.to_bytes(8, "little")) + 8 * 0x88
        for b in x.to_bytes(8, "little"):
            prev ^= (b + shift) & 0xFF
            out.append(prev)
    return bytes(out)


def build(version):
    body = bytearray(280)
    body[24:24 + len(version)] = version.encode("ascii")
    return encrypt(bytes(body))


def current_version():
    with urllib.request.urlopen(VERSION_URL, timeout=30) as r:
        text = r.read().decode("utf-8")
    m = re.search(rf"^\s*CLIENT_VER\s*=\s*['\"]({VERSION_FORMAT})['\"]", text, re.M)
    if not m:
        sys.exit("Couldn't find CLIENT_VER in the Phoenix source. Pass the version yourself.")
    return m.group(1)


def main():
    if len(sys.argv) > 2 or sys.argv[1:] in (["-h"], ["--help"]):
        sys.exit(__doc__)
    for version, digest in KNOWN_GOOD.items():
        if hashlib.sha256(build(version)).hexdigest() != digest:
            sys.exit(f"Self-test failed for {version}. Nothing was written.")
    if len(sys.argv) == 2:
        version = sys.argv[1]
    else:
        try:
            version = current_version()
        except OSError as e:
            sys.exit(f"Couldn't download the current version ({e}). Pass it yourself.")
    if not re.fullmatch(VERSION_FORMAT, version, re.ASCII):
        sys.exit(f"'{version}' isn't a version. Expected something like 30261204_0.")
    data = build(version)
    OUTPUT.write_bytes(data)
    print(f"Wrote {OUTPUT} for version {version}")
    print(f"SHA-256: {hashlib.sha256(data).hexdigest().upper()}")


if __name__ == "__main__":
    main()
