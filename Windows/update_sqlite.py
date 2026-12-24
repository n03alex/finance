"""CI only: install the official, hash-verified Windows x64 SQLite runtime."""
import hashlib
import io
import os
from pathlib import Path
import sys
import urllib.request
import zipfile

VERSION = "3.55.0"
URL = "https://sqlite.org/2026/sqlite-dll-win-x64-3550000.zip"
SHA3_256 = "5f7a30b2c16df8173222e9f2d32713ee894c0b8bc71e378d5880043ed3820a14"

if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Only run this script in the dedicated Windows GitHub Actions runner.")
with urllib.request.urlopen(URL, timeout=60) as response:
    data = response.read(5_000_001)
if len(data) > 5_000_000 or hashlib.sha3_256(data).hexdigest() != SHA3_256:
    raise SystemExit("SQLite download did not match the official SHA3-256 checksum.")
with zipfile.ZipFile(io.BytesIO(data)) as archive:
    entry = archive.getinfo("sqlite3.dll")
    if entry.file_size > 10_000_000:
        raise SystemExit("Unexpected SQLite DLL size.")
    dll = archive.read(entry)
    if not dll.startswith(b"MZ"):
        raise SystemExit("Expected a Windows DLL.")
root = Path(sys.base_prefix)
target = root / "DLLs" / "sqlite3.dll"
if not target.is_file():
    raise SystemExit(f"Python's SQLite DLL not found: {target}")
target.write_bytes(dll)
print(f"Installed verified SQLite {VERSION} in isolated CI runtime")
