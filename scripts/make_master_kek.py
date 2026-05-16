"""One-shot helper: print a fresh MASTER_KEK_BASE64 line for .env.

Usage:
    python -m scripts.make_master_kek
    # then copy the printed line into your .env file
"""
import base64
import os


def main() -> None:
    kek = base64.b64encode(os.urandom(32)).decode("ascii")
    print(f"MASTER_KEK_BASE64={kek}")


if __name__ == "__main__":
    main()
