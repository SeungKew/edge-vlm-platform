"""Provision a device token (prints plaintext once; only the hash is stored)."""
from __future__ import annotations

import argparse
import os
import secrets
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from server.app import config
from server.app.db import Database


TOKEN_WORDS: tuple[str, ...] = tuple((
    "apple berry cherry grape lemon mango melon olive peach pear plum banana orange kiwi coconut papaya "
    "ant bear bird cat cow deer dog duck fish fox frog goat horse lion panda tiger "
    "beach brook cloud coral dawn dusk field flame forest hill lake moon ocean rain river snow "
    "aqua blue brown gold green ivory jade lilac lime navy pink red rose teal white yellow "
    "arrow bell boat book box brush clock coin cup drum flag globe key lamp pen star "
    "birch cedar daisy fern grass leaf lily lotus maple moss oak palm pine reed root tulip "
    "bread cake candy cocoa cream honey juice milk mint pasta pizza rice salad soup spice toast "
    "calm clear cozy eager fair fresh glad kind lucky merry neat quick quiet ready smart sunny"
).split())


def generate_device_token() -> str:
    """Readable random credential: four words followed by three four-digit groups."""
    words = [secrets.choice(TOKEN_WORDS) for _ in range(4)]
    digits = [f"{secrets.randbelow(10000):04d}" for _ in range(3)]
    return "-".join(words + digits)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--token", default=None, help="Use given token instead of generating")
    ap.add_argument("--db", default=config.DB_PATH)
    args = ap.parse_args()
    token = args.token or generate_device_token()
    os.makedirs(os.path.dirname(os.path.abspath(args.db)) or ".", exist_ok=True)
    Database(args.db).upsert_device(args.device_id, token, args.name)
    print(f"device_id={args.device_id}")
    print(f"token={token}  # store securely; server keeps only the hash")


if __name__ == "__main__":
    main()
