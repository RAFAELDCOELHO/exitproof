"""SHA-256 manifest for the data files.

    python3 tools/checksums.py write  <manifest> <dir>   # record hashes of every file in <dir>
    python3 tools/checksums.py check  <manifest>         # compare files against the manifest
"""
import hashlib
import sys
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(manifest, folder):
    lines = [f"{digest(p)}  {p.as_posix()}" for p in sorted(Path(folder).rglob("*")) if p.is_file()]
    Path(manifest).write_text("\n".join(lines) + "\n")


def check(manifest):
    bad = 0
    entries = [line.split("  ", 1) for line in Path(manifest).read_text().splitlines() if line.strip()]
    for want, name in entries:
        ok = Path(name).is_file() and digest(name) == want
        print(f"{name}: {'OK' if ok else 'FAILED'}")
        bad += not ok
    if bad:
        print(f"{bad} of {len(entries)} files FAILED")
        return 1
    print(f"all {len(entries)} files OK")
    return 0


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    sys.exit(write(*args) or 0 if cmd == "write" else check(*args))
