#!/usr/bin/env python3
"""Import local topic folders into a Google Sheet via a Google Apps Script web app."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")

    return values


def env_value(env_file: dict[str, str], key: str, default: str | None = None) -> str | None:
    return os.environ.get(key) or env_file.get(key) or default


def parse_markdown(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text

    front_matter_text, body = match.groups()
    front_matter: dict[str, str] = {}

    for line in front_matter_text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        front_matter[key.strip()] = value.strip().strip('"').strip("'")

    return front_matter, body.strip()


def compact_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def topic_description(front_matter: dict[str, str], body: str, source: str) -> str:
    short_description = compact_text(front_matter.get("short_description", ""))
    body_description = compact_text(body)

    if source == "body":
        return body_description
    if source == "combined":
        parts = [part for part in (short_description, body_description) if part]
        return "\n\n".join(parts)

    return short_description or body_description


def iter_topics(topics_dir: Path, description_source: str) -> list[dict[str, str]]:
    topics: list[dict[str, str]] = []

    for child in sorted(topics_dir.iterdir(), key=lambda item: item.name.lower()):
        if not child.is_dir():
            continue

        markdown_path = child / "index.md"
        if not markdown_path.exists():
            continue

        front_matter, body = parse_markdown(markdown_path)
        topic_name = front_matter.get("topic", "").strip() or child.name
        topic_desc = topic_description(front_matter, body, description_source)

        topics.append(
            {
                "uuid": str(uuid.uuid4()),
                "topic_name": topic_name,
                "topic_desc": topic_desc,
            }
        )

    return topics


def call_json(url: str, payload: dict[str, Any] | None = None, params: dict[str, str] | None = None) -> dict[str, Any]:
    request_url = url
    if params:
        request_url = f"{url}?{urlencode(params)}"

    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(request_url, data=data, headers=headers, method="POST" if payload is not None else "GET")

    try:
        with urlopen(request, timeout=60) as response:
            response_text = response.read().decode("utf-8")
    except HTTPError as err:
        details = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Apps Script HTTP error {err.code}: {details}") from err
    except URLError as err:
        raise RuntimeError(f"Could not reach Apps Script endpoint: {err.reason}") from err

    try:
        result = json.loads(response_text)
    except json.JSONDecodeError as err:
        raise RuntimeError(f"Apps Script returned non-JSON response: {response_text[:500]}") from err

    if not result.get("ok"):
        raise RuntimeError(f"Apps Script error: {result.get('error', 'unknown error')}")

    return result


def chunked(items: list[dict[str, str]], size: int) -> list[list[dict[str, str]]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def main() -> int:
    env_file = load_env(Path(".env"))

    parser = argparse.ArgumentParser(description="Import topic folders into a Google Sheet.")
    parser.add_argument("--topics-dir", default=env_value(env_file, "TOPICS_DIR", "topics"))
    parser.add_argument("--url", default=env_value(env_file, "GOOGLE_APPS_SCRIPT_URL"))
    parser.add_argument("--token", default=env_value(env_file, "GOOGLE_APPS_SCRIPT_TOKEN", ""))
    parser.add_argument("--sheet-name", default=env_value(env_file, "SHEET_NAME", "main"))
    parser.add_argument(
        "--description-source",
        choices=("short", "body", "combined"),
        default=env_value(env_file, "DESCRIPTION_SOURCE", "short"),
    )
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    topics_dir = Path(args.topics_dir)
    if not topics_dir.exists() or not topics_dir.is_dir():
        print(f"Topics directory not found: {topics_dir}", file=sys.stderr)
        return 1

    if not args.url or "YOUR_DEPLOYMENT_ID" in args.url:
        print("Set GOOGLE_APPS_SCRIPT_URL in .env or pass --url.", file=sys.stderr)
        return 1

    token = args.token if args.token != "change-me" else ""
    local_topics = iter_topics(topics_dir, args.description_source)

    params = {"action": "topics", "sheetName": args.sheet_name}
    if token:
        params["token"] = token

    remote = call_json(args.url, params=params)
    existing = {str(topic).strip().lower() for topic in remote.get("topics", []) if str(topic).strip()}
    missing = [topic for topic in local_topics if topic["topic_name"].strip().lower() not in existing]

    print(f"Found {len(local_topics)} local topics.")
    print(f"Found {len(existing)} existing sheet topics.")
    print(f"Need to add {len(missing)} topics.")

    if args.dry_run:
        for topic in missing[:20]:
            print(f"DRY RUN: {topic['topic_name']}")
        if len(missing) > 20:
            print(f"DRY RUN: ...and {len(missing) - 20} more")
        return 0

    added_total = 0
    skipped_total = 0

    for batch in chunked(missing, args.batch_size):
        payload = {
            "action": "appendTopics",
            "sheetName": args.sheet_name,
            "token": token,
            "topics": batch,
        }
        result = call_json(args.url, payload=payload)
        added_total += int(result.get("addedCount", 0))
        skipped_total += int(result.get("skippedCount", 0))

    print(f"Added {added_total} topics.")
    print(f"Skipped {skipped_total} topics during append.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
