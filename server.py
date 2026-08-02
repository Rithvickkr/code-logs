from __future__ import annotations

import os
import sys
from datetime import date, datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import send as summary  # noqa: E402  (needs HERE on sys.path first)

LOG_DIR = Path(os.environ.get("WORKLOG_DIR") or HERE / "logs")

mcp = FastMCP("worklog")


def _log_path(when: date) -> Path:
    return LOG_DIR / f"{when:%Y-%m-%d}.md"


def _clean_project(project: str | None) -> str:
    """Fall back to the folder the session is running in, then to 'general'."""
    name = (project or "").strip().strip("#").strip()
    if not name:
        name = Path.cwd().name
    name = " ".join(name.split())
    return name or "general"


def _format_entry(text: str, when: datetime) -> str:
    """One bullet, with continuation lines indented so the list stays valid."""
    lines = [line.rstrip() for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    first, *rest = lines
    out = [f"- {when:%H:%M} {first}"]
    out.extend(f"  {line}" for line in rest)
    return "\n".join(out)


def _insert_under_heading(text: str, heading: str, bullet: str) -> str:
    """Add the bullet at the end of its project section, creating it if needed."""
    lines = text.splitlines()

    start = next((i for i, l in enumerate(lines) if l.strip() == heading), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines.extend(["", heading, "", bullet])
        return "\n".join(lines) + "\n"

    end = next(
        (j for j in range(start + 1, len(lines)) if lines[j].startswith("## ")),
        len(lines),
    )
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines.insert(end, bullet)
    return "\n".join(lines) + "\n"


@mcp.tool()
def log_work(entry: str, project: str | None = None) -> str:
    """Record one thing the user got done today, filed under its project.

    Call this after each meaningful unit of work lands — a feature shipped, a
    bug fixed, a decision made, a file created, a question answered that
    changed the plan. Write it as a short past-tense statement of what was
    accomplished, the way it would read in the user's standup the next
    morning: what changed, not how it was done. One call per item; don't batch
    a whole session into a single entry, and don't log routine steps like
    reading a file or running a test that passed.

    Args:
        entry: What got done, e.g. "Added project grouping to the daily log".
        project: Which project it belongs to — usually the working directory's
            name. Defaults to that if omitted.

    Returns:
        Confirmation naming the file and section the entry landed in.
    """
    now = datetime.now()
    bullet = _format_entry(entry, now)
    if not bullet:
        return "Nothing logged: entry was empty."

    name = _clean_project(project)
    heading = f"## {name}"
    path = _log_path(now.date())
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        text = f"# {now:%Y-%m-%d}\n"

    path.write_text(_insert_under_heading(text, heading, bullet), encoding="utf-8")
    return f"Logged under '{name}' in {path.name} at {now:%H:%M}."


@mcp.tool()
def send_summary(day: str | None = None) -> str:
    """Send the day's work log to Telegram now, on the user's request.

    Use this when the user asks for their log to be sent — "send me today's
    summary", "send it", "text me what I did yesterday". A scheduled job
    already sends today's log every night, so there is no need to call this
    unprompted.

    Args:
        day: YYYY-MM-DD. Defaults to today.

    Returns:
        What was sent, or why it wasn't.
    """
    summary.load_env()
    try:
        target = (
            datetime.strptime(day, "%Y-%m-%d").date() if day else datetime.now().date()
        )
    except ValueError:
        return f"'{day}' is not a valid date. Use YYYY-MM-DD."

    sections = summary.read_sections(target)
    if not sections:
        return f"Nothing logged for {target}, so nothing was sent."

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return (
            "Can't send: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are not set. "
            f"Add them to {summary.ENV_FILE}."
        )

    message = summary.build_message(target, sections)
    try:
        for part in summary.chunk(message):
            summary.send(token, chat_id, part)
    except Exception as exc:  # network or API rejection — report, don't crash
        return f"Failed to send: {exc}"

    total = sum(len(entries) for _, entries in sections)
    return (
        f"Sent {total} entr{'y' if total == 1 else 'ies'} "
        f"across {len(sections)} project(s) for {target}."
    )


if __name__ == "__main__":
    mcp.run()
