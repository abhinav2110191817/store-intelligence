from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from urllib import request


def post_batch(api_url: str, batch: list[dict]) -> None:
    data = json.dumps(batch).encode("utf-8")
    req = request.Request(
        api_url.rstrip("/") + "/events/ingest",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=10) as response:
        print(response.read().decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay JSONL events into the API.")
    parser.add_argument("--events", type=Path, default=Path("data/sample/events.jsonl"))
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--delay", type=float, default=0.5)
    args = parser.parse_args()

    batch: list[dict] = []
    with args.events.open("r", encoding="utf-8") as handle:
        for line in handle:
            batch.append(json.loads(line))
            if len(batch) >= args.batch_size:
                post_batch(args.api_url, batch)
                batch.clear()
                time.sleep(args.delay)
    if batch:
        post_batch(args.api_url, batch)


if __name__ == "__main__":
    main()
