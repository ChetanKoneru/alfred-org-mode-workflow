"""Convert plain text into org-mode entries and append them to an org file."""

from __future__ import annotations

import datetime as dt
import os
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

WEEKDAYS: dict[str, int] = {
    "montag": 0,
    "monday": 0,
    "dienstag": 1,
    "tuesday": 1,
    "mittwoch": 2,
    "wednesday": 2,
    "donnerstag": 3,
    "thursday": 3,
    "freitag": 4,
    "friday": 4,
    "samstag": 5,
    "saturday": 5,
    "sonntag": 6,
    "sunday": 6,
}

RELATIVE_DATES: dict[str, int] = {
    "heute": 0,
    "today": 0,
    "morgen": 1,
    "tomorrow": 1,
}

# Org-mode uses English weekday abbreviations, independent of the macOS locale.
_WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_FULL_DATE_PATTERN = re.compile(
    r"(?<!\d)(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})(?!\d)"
)
_SHORT_DATE_PATTERN = re.compile(r"(?<!\d)(?P<day>\d{1,2})\.(?P<month>\d{1,2})(?!\d)(?!\.\d)")
_TIME_PATTERN = re.compile(r"\s(?P<hour>\d{1,2}):(?P<minute>\d{2})(?!\d)")


def _ends_with_newline(path: Path) -> bool:
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            return False
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


class OrgmodeEntry:
    """Create an org-mode heading with an optional body and append it to a file.

    Supported features:
        - convert relative dates like "Tuesday", "tomorrow", "morgen", and
          "montag" into org-mode timestamps
        - convert absolute dates like "01.10 15:00" into org-mode timestamps
        - convert ``S:`` and ``DL:`` patterns into SCHEDULED/DEADLINE keywords
        - add priority tags, a creation date, and smart line breaks
    """

    # Matches a generated org timestamp, including an optional time.
    date_format_regex = r"<\d{4}-\d{2}-\d{2} [A-Z][a-z]{2}(?: \d{1,2}:\d{2})?>"

    def __init__(self) -> None:
        self.inbox_file: str | Path = Path.home() / "inbox.org"
        self.delimiter = "::"

        # Depth of the heading. A value of "\n* " creates a top-level heading.
        self.heading_suffix = "\n* "

        # Smart line breaks: replace a pattern such as two spaces with a newline.
        self.smart_line_break = True
        self.line_break_pattern = r"\s\s"
        self.line_break_char = "\n"

        # Collapse repeated spaces and trim the body.
        self.cleanup_spaces = True

        # Add priority tags to the heading: #b => [#B].
        self.use_priority_tags = True
        self.priority_tag = "#"

        # Add a CREATED property to the entry.
        self.add_creation_date = True
        self.creation_date_format = ":PROPERTIES:\n:CREATED: [%s-%s-%s %s]\n:END:"

        # Replace absolute and relative dates in the body.
        self.replace_absolute_dates = True
        self.replace_relative_dates = True
        self.date_format = "<%s-%s-%s %s>"
        self.weekdays = dict(WEEKDAYS)
        self.relative_dates = dict(RELATIVE_DATES)

        # S: => SCHEDULED: <...>
        self.convert_scheduled = True
        self.scheduled_pattern = "S:"
        self.scheduled_keyword = "SCHEDULED: "

        # DL: => DEADLINE: <...>
        self.convert_deadlines = True
        self.deadline_pattern = "DL:"
        self.deadline_keyword = "DEADLINE: "

        self.message_format: list[str] = [
            "Added '%s' to %s.",
            "Added '%s\n%s' to %s.",
        ]

        # Filled by format_entry(); kept as attributes for create_message() and
        # for backwards compatibility with the original class API.
        self.heading = ""
        self.body: str | None = None

        # Injectable clock, which makes the date conversions testable.
        self.now: Callable[[], dt.datetime] = dt.datetime.now

    def encode(self, string: str) -> str:
        """Normalize the input string to NFC unicode."""
        return unicodedata.normalize("NFC", string)

    def add_entry(self, string: str) -> str:
        """Format an entry, append it to the inbox, and return a status message."""
        entry = self.format_entry(self.encode(string))
        self.write_to_file(entry)
        return self.create_message()

    def write_to_file(self, string: str) -> None:
        """Append an entry to the inbox, ensuring a single separating newline."""
        path = Path(self.inbox_file).expanduser()
        if not path.parent.exists():
            raise FileNotFoundError(f"Inbox directory does not exist: {path.parent}")

        string = string.lstrip("\n")
        if path.exists() and path.stat().st_size > 0 and not _ends_with_newline(path):
            string = f"\n{string}"

        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(string)

    def format_entry(self, string: str) -> str:
        """Convert input text into an org-mode entry."""
        items = self.split_string(string)
        heading = items[0].strip()
        body = items[1].strip() if len(items) > 1 else ""
        deadline: str | None = None
        scheduled: str | None = None

        if not heading:
            raise ValueError("The entry heading is empty.")

        if body:
            if self.replace_absolute_dates:
                body = self.convert_absolute_date(body)
            if self.replace_relative_dates:
                body = self.replace_date(body)
            if self.smart_line_break:
                body = self.convert_line_breaks(body)
            if self.convert_deadlines:
                deadline, body = self.get_deadline_date(body)
            if self.convert_scheduled:
                scheduled, body = self.get_scheduled_date(body)
            if self.cleanup_spaces:
                body = self.remove_double_spaces(body)
                body = self.remove_leading_trailing_spaces(body)
            body = body.strip()

        if self.use_priority_tags:
            heading = self.add_priority(heading)

        self.heading = heading
        self.body = body or None

        lines = [f"{self.heading_suffix}{heading}"]
        if deadline is not None:
            lines.append(deadline)
        if scheduled is not None:
            if deadline is not None:
                lines[-1] = f"{lines[-1]} {scheduled}"
            else:
                lines.append(scheduled)
        if self.add_creation_date:
            lines.append(self.get_creation_date())
        if self.body is not None:
            lines.append(self.body)

        return "\n".join(lines)

    def split_string(self, string: str) -> list[str]:
        """Split the input into heading and body at the first delimiter."""
        if not self.delimiter:
            return [string]
        return string.split(self.delimiter, 1)

    def replace_date(self, string: str) -> str:
        """Replace relative dates such as "monday" with org-mode timestamps."""
        names = sorted({*self.weekdays, *self.relative_dates}, key=len, reverse=True)
        if not names:
            return string
        expression = r"\b(?:" + "|".join(map(re.escape, names)) + r")\b"
        pattern = re.compile(expression, re.IGNORECASE)
        return pattern.sub(lambda match: self.convert_date(match.group()), string)

    def convert_date(self, string: str) -> str:
        """Convert a relative date name into an org-mode timestamp."""
        date = self.now() + dt.timedelta(days=self.convert_relative_date(string))
        return self.format_date(date, self.date_format)

    def convert_relative_date(self, string: str) -> int:
        """Return the number of days between today and a relative date name."""
        key = string.lower()
        if key in self.relative_dates:
            return self.relative_dates[key]
        if key in self.weekdays:
            current = self.now().weekday()
            delta = (self.weekdays[key] - current) % 7
            return delta or 7
        return 0

    def format_date(self, date: dt.date | dt.datetime, date_format: str) -> str:
        """Format a date with an org-mode style ``%s`` format string."""
        weekday = _WEEKDAY_NAMES[date.weekday()]
        return date_format % (
            f"{date.year:04d}",
            f"{date.month:02d}",
            f"{date.day:02d}",
            weekday,
        )

    def convert_absolute_date(self, string: str) -> str:
        """Convert dates like ``01.10.2026`` or ``01.10 15:00`` to org timestamps."""
        today = self.now().date()
        match = _FULL_DATE_PATTERN.search(string)

        if match is not None:
            try:
                date = dt.date(
                    int(match["year"]),
                    int(match["month"]),
                    int(match["day"]),
                )
            except ValueError:
                return string
        else:
            match = _SHORT_DATE_PATTERN.search(string)
            if match is None:
                return string
            try:
                date = dt.date(today.year, int(match["month"]), int(match["day"]))
            except ValueError:
                return string
            if date < today:
                try:
                    date = date.replace(year=today.year + 1)
                except ValueError:
                    return string

        end = match.end()
        time_text = ""
        time_match = _TIME_PATTERN.match(string, end)
        if time_match is not None:
            hour = int(time_match["hour"])
            minute = int(time_match["minute"])
            if hour <= 23 and minute <= 59:
                time_text = f" {hour:02d}:{minute:02d}"
                end = time_match.end()

        timestamp = f"<{date:%Y-%m-%d} {_WEEKDAY_NAMES[date.weekday()]}{time_text}>"
        return f"{string[: match.start()]}{timestamp}{string[end:]}"

    def get_creation_date(self) -> str:
        """Return the CREATED property block for the current time."""
        return self.format_date(self.now(), self.creation_date_format)

    def add_priority(self, heading: str) -> str:
        """Convert a leading priority marker like ``#b`` into ``[#B]``."""
        if not self.priority_tag:
            return heading

        tag = re.escape(self.priority_tag)
        pattern = re.compile(
            rf"^(?P<task>TODO\s+)?{tag}(?P<value>[0-9A-Za-z])(?:\s+(?P<rest>.*))?$",
            re.IGNORECASE,
        )
        match = pattern.match(heading)
        if match is None:
            return heading

        task = "TODO " if match["task"] else ""
        rest = match["rest"] or ""
        return f"{task}[#{match['value'].upper()}] {rest}".rstrip()

    def convert_line_breaks(self, string: str) -> str:
        """Replace the configured line-break pattern with a newline."""
        if not self.line_break_pattern:
            return string
        return re.sub(
            self.line_break_pattern,
            self.line_break_char,
            string,
            flags=re.IGNORECASE,
        )

    def remove_double_spaces(self, string: str) -> str:
        """Collapse repeated spaces and tabs without touching line breaks."""
        return re.sub(r"[ \t]{2,}", " ", string)

    def remove_leading_trailing_spaces(self, string: str) -> str:
        """Strip surrounding whitespace and trailing whitespace on each line."""
        return "\n".join(line.rstrip() for line in string.splitlines()).strip()

    # Kept for backwards compatibility with the original (misspelled) method.
    remove_leading_trailling_spaces = remove_leading_trailing_spaces

    def get_deadline_date(self, string: str) -> tuple[str | None, str]:
        """Extract ``DL: <date>`` from the body and return a DEADLINE keyword."""
        return self._extract_date(
            string,
            self.deadline_pattern,
            self.deadline_keyword,
        )

    def get_scheduled_date(self, string: str) -> tuple[str | None, str]:
        """Extract ``S: <date>`` from the body and return a SCHEDULED keyword."""
        return self._extract_date(
            string,
            self.scheduled_pattern,
            self.scheduled_keyword,
        )

    def _extract_date(
        self,
        string: str,
        pattern: str,
        keyword: str,
    ) -> tuple[str | None, str]:
        if not pattern:
            return None, string

        expression = rf"{re.escape(pattern)}\s*({self.date_format_regex})"
        compiled = re.compile(expression, re.IGNORECASE)
        match = compiled.search(string)
        if match is None:
            return None, string
        return f"{keyword}{match.group(1)}", compiled.sub("", string, count=1)

    def create_message(self) -> str:
        """Create the notification message for the last formatted entry."""
        filename = Path(self.inbox_file).name
        if self.body is None:
            return self.message_format[0] % (self.heading, filename)
        return self.message_format[1] % (self.heading, self.body, filename)
