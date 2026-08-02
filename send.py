from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_FILE = HERE / ".env"
API = "https://api.telegram.org/bot{token}/sendMessage"

# Telegram rejects messages over 4096 characters; leave room for the header.
MAX_MESSAGE_CHARS = 3900
TIMEOUT_SECONDS = 30


def load_env() -> None:
    """Load .env into os.environ without overriding what's already set."""
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def log_dir() -> Path:
    return Path(os.environ.get("WORKLOG_DIR") or HERE / "logs")


def read_sections(day: date) -> list[tuple[str, list[str]]]:
    """Return [(project, [entry, ...]), ...] from that day's log, in file order."""
    path = log_dir() / f"{day:%Y-%m-%d}.md"
    if not path.exists():
        return []

    sections: list[tuple[str, list[str]]] = []
    current: list[str] | None = None

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("## "):
            current = []
            sections.append((line[3:].strip() or "general", current))
        elif line.startswith("#"):
            continue  # the date header
        elif line.startswith("- "):
            if current is None:  # bullets written before any project heading
                current = []
                sections.append(("general", current))
            current.append(line[2:])
        elif current:
            # Continuation of the previous bullet.
            current[-1] += "\n  " + line.strip()

    return [(name, entries) for name, entries in sections if entries]


def build_message(day: date, sections: list[tuple[str, list[str]]]) -> str:
    header = f"Work log — {day:%a %d %b %Y}"
    if not sections:
        return f"{header}\n\nNothing logged today."
    blocks = [header]
    for name, entries in sections:
        bullets = "\n".join(f"• {e}" for e in entries)
        blocks.append(f"{name}\n{bullets}")
    return "\n\n".join(blocks)


def chunk(message: str, limit: int = MAX_MESSAGE_CHARS) -> list[str]:
    """Split on line boundaries so bullets aren't cut in half."""
    if len(message) <= limit:
        return [message]

    chunks: list[str] = []
    current = ""
    for line in message.splitlines():
        # A single line longer than the limit gets hard-split.
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) + 1 > limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def send(token: str, chat_id: str, text: str) -> None:
    payload = json.dumps(
        {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    ).encode("utf-8")
    request = urllib.request.Request(
        API.format(token=token),
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram rejected the message: {result}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="YYYY-MM-DD; defaults to today")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the message instead of sending"
    )
    parser.add_argument(
        "--skip-if-empty",
        action="store_true",
        help="send nothing when the day has no entries",
    )
    args = parser.parse_args()

    # Log entries are UTF-8; the Windows console pipe often is not.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    load_env()

    day = (
        datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else date.today()
    )
    sections = read_sections(day)
    total = sum(len(entries) for _, entries in sections)

    if not sections and args.skip_if_empty:
        print(f"No entries for {day}; nothing sent.")
        return 0

    message = build_message(day, sections)

    if args.dry_run:
        print(message)
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set "
            f"(in the environment or {ENV_FILE}).",
            file=sys.stderr,
        )
        return 1

    try:
        for part in chunk(message):
            send(token, chat_id, part)
    except (urllib.error.URLError, RuntimeError) as exc:
        print(f"Failed to send summary: {exc}", file=sys.stderr)
        return 1

    print(
        f"Sent {total} entr{'y' if total == 1 else 'ies'} "
        f"across {len(sections)} project(s) for {day}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
