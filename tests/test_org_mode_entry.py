from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from org_mode_capture.org_mode_entry import OrgmodeEntry


@pytest.fixture
def org(tmp_path: Path) -> OrgmodeEntry:
    entry = OrgmodeEntry()
    entry.inbox_file = tmp_path / "inbox.org"
    entry.now = lambda: dt.datetime(2026, 11, 24, 9, 30)
    return entry


def test_add_entry_formats_heading_body_and_dates(org: OrgmodeEntry) -> None:
    org.add_entry("TODO #A Buy milk:: DL:tomorrow S:monday at 23.09.2014 12:00  and  tomorrow")

    assert Path(org.inbox_file).read_text(encoding="utf-8") == (
        "* TODO [#A] Buy milk\n"
        "DEADLINE: <2026-11-25 Wed> SCHEDULED: <2026-11-30 Mon>\n"
        ":PROPERTIES:\n"
        ":CREATED: [2026-11-24 Tue]\n"
        ":END:\n"
        "at <2014-09-23 Tue 12:00>\n"
        "and\n"
        "<2026-11-25 Wed>"
    )


def test_empty_file_does_not_start_with_a_blank_line(org: OrgmodeEntry) -> None:
    org.add_entry("TODO First")

    content = Path(org.inbox_file).read_text(encoding="utf-8")
    assert content.startswith("* TODO First")
    assert not content.startswith("\n")


def test_entries_are_separated_by_one_newline(org: OrgmodeEntry) -> None:
    org.add_entry("TODO First")
    org.add_entry("TODO Second")

    content = Path(org.inbox_file).read_text(encoding="utf-8")
    assert ":END:\n* TODO Second" in content
    assert "\n\n* TODO Second" not in content


def test_split_string_only_splits_at_first_delimiter(org: OrgmodeEntry) -> None:
    assert org.split_string("Heading:: body:: with delimiter") == [
        "Heading",
        " body:: with delimiter",
    ]


def test_priority_is_added_after_todo(org: OrgmodeEntry) -> None:
    assert org.add_priority("TODO #b Buy milk") == "TODO [#B] Buy milk"
    assert org.add_priority("#c A note") == "[#C] A note"
    assert org.add_priority("TODO Buy milk") == "TODO Buy milk"


def test_relative_date_for_today_is_next_week(org: OrgmodeEntry) -> None:
    org.now = lambda: dt.datetime(2026, 11, 23, 9, 30)  # Monday

    assert org.convert_date("monday") == "<2026-11-30 Mon>"


def test_short_absolute_date_rolls_into_next_year(org: OrgmodeEntry) -> None:
    assert org.convert_absolute_date("22.10 13:00") == "<2027-10-22 Fri 13:00>"


def test_absolute_date_without_time(org: OrgmodeEntry) -> None:
    assert org.convert_absolute_date("23.09.2014") == "<2014-09-23 Tue>"


def test_invalid_absolute_date_is_left_alone(org: OrgmodeEntry) -> None:
    assert org.convert_absolute_date("31.02 10:00") == "31.02 10:00"


def test_smart_line_breaks_are_not_collapsed_by_cleanup(org: OrgmodeEntry) -> None:
    entry = org.format_entry("TODO Break:: first  second")

    assert entry.endswith("\nfirst\nsecond")


def test_cleanup_collapses_spaces_within_lines(org: OrgmodeEntry) -> None:
    org.smart_line_break = False
    org.replace_absolute_dates = False
    org.replace_relative_dates = False
    org.convert_deadlines = False
    org.convert_scheduled = False
    org.add_creation_date = False

    entry = org.format_entry("TODO Clean:: a  b\t\tc")

    assert entry == "\n* TODO Clean\na b c"


def test_empty_heading_raises(org: OrgmodeEntry) -> None:
    with pytest.raises(ValueError, match="heading is empty"):
        org.format_entry(":: body")


def test_message_without_body(org: OrgmodeEntry) -> None:
    message = org.add_entry("TODO Buy milk")

    assert message == "Added 'TODO Buy milk' to inbox.org."


def test_unicode_is_normalized(org: OrgmodeEntry) -> None:
    org.add_entry("TODO Cafe\u0301")

    content = Path(org.inbox_file).read_text(encoding="utf-8")
    assert "Caf\u00e9" in content
