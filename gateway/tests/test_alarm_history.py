from datetime import date, datetime, timedelta, timezone

from app.alarm_file import parse_line, read_new
from app.alarm_history import compile_events, load
from conftest import SAMPLES

WIB = timezone(timedelta(hours=7))


def line(tag, raised, ack_pending, active, norm="", ack="", msg=None, typ=2):
    """One .alh line (format 005). Times are 'dd/mm/yyyy HH:MM:SS.mmm' or ''."""
    d, t = raised.split()
    nd, nt = norm.split() if norm else ("", "")
    ad, at = ack.split() if ack else ("", "")
    msg = msg or f"{tag} Hi Alarm"
    return (f"005|{d}|{t}|{tag}|{msg}|{ack_pending}|{active}|28.000000|1|0|a|{typ}|1|{nd}|{nt}|{ad}|{at}|support| |support|PC|"
            f"28.000000|-420|0|49:0:0:{typ}| ||")


def rows_of(*lines):
    return compile_events([parse_line(x) for x in lines])


R = "30/10/2026 13:00:00.000"


def test_normalized_then_acknowledged_is_one_row():
    [r] = rows_of(line("rT2", R, 1, 1),
                  line("rT2", R, 1, 0, norm="30/10/2026 13:05:00.000"),
                  line("rT2", R, 0, 0, norm="30/10/2026 13:05:00.000", ack="30/10/2026 13:09:00.000"))
    assert (r.tag, r.message, r.alarm_type, r.status) == ("rT2", "rT2 Hi Alarm", 2, "closed")
    assert r.active_at == datetime(2026, 10, 30, 13, tzinfo=WIB)
    assert r.normalized_at == datetime(2026, 10, 30, 13, 5, tzinfo=WIB) and r.acked_at == datetime(2026, 10, 30, 13, 9, tzinfo=WIB)


def test_acknowledged_then_normalized():
    [r] = rows_of(line("rT2", R, 1, 1),
                  line("rT2", R, 0, 1, ack="30/10/2026 13:02:00.000"),
                  line("rT2", R, 0, 0, norm="30/10/2026 13:07:00.000", ack="30/10/2026 13:02:00.000"))
    assert r.status == "closed" and r.acked_at.minute == 2 and r.normalized_at.minute == 7


def test_each_stage_has_its_own_status():
    assert rows_of(line("a", R, 1, 1))[0].status == "active"
    assert rows_of(line("a", R, 1, 1), line("a", R, 0, 1, ack="30/10/2026 13:02:00.000"))[0].status == "acked"
    never_acked = rows_of(line("a", R, 1, 1), line("a", R, 1, 0, norm="30/10/2026 13:05:00.000"))[0]
    assert never_acked.status == "normalized" and never_acked.acked_at is None


def test_new_raise_of_the_same_alarm_is_a_new_row():
    rows = rows_of(line("rT2", R, 1, 1), line("rT2", R, 1, 0, norm="30/10/2026 13:05:00.000"),
                   line("rT2", "30/10/2026 14:00:00.000", 1, 1))
    assert [r.status for r in sorted(rows, key=lambda r: r.active_at)] == ["normalized", "active"]


def test_two_alarms_of_one_tag_at_the_same_moment_stay_apart():
    rows = rows_of(line("rT2", R, 1, 1, msg="T2 HiHi", typ=1), line("rT2", R, 1, 1, msg="T2 Hi", typ=2),
                   line("rT2", R, 1, 0, msg="T2 Hi", typ=2, norm="30/10/2026 13:05:00.000"))
    assert {(r.message, r.status) for r in rows} == {("T2 HiHi", "active"), ("T2 Hi", "normalized")}


def test_follow_up_line_without_its_raise_line_still_counts():
    """The raise line can sit in an earlier file: every line repeats the raise time, so the row is still right."""
    [r] = rows_of(line("rT2", R, 0, 0, norm="30/10/2026 13:05:00.000", ack="30/10/2026 13:09:00.000"))
    assert r.status == "closed" and r.active_at.hour == 13


def test_legacy_sample_tank_lifecycles():
    events, _ = read_new(SAMPLES / "al120823_legacy2012_utf16.alh", 0)
    rows = sorted(compile_events(events), key=lambda r: r.active_at)  # 17 lines: 5 alarms x 3 lines + 2 never closed
    assert [r.status for r in rows] == ["active"] + ["closed"] * 5 + ["active"]
    assert rows[1].normalized_at < rows[1].acked_at and rows[2].acked_at < rows[2].normalized_at  # either order


def _write(folder, day, *lines, utf16=False):
    text = "﻿Alarm Summary\n" + "".join(x + "\n" for x in lines)
    (folder / f"al{day:%y%m%d}.alh").write_bytes(text.encode("utf-16-le") if utf16 else text.encode("utf-8"))


def test_load_reads_one_day_ahead_for_follow_ups(tmp_path):
    late = "30/10/2026 23:59:00.000"
    _write(tmp_path, date(2026, 10, 30), line("late", late, 1, 1), line("early", "30/10/2026 01:00:00.000", 1, 1))
    _write(tmp_path, date(2026, 10, 31), line("late", late, 1, 0, norm="31/10/2026 00:10:00.000"),
           line("next", "31/10/2026 08:00:00.000", 1, 1), utf16=True)
    _write(tmp_path, date(2026, 11, 1), line("early", "30/10/2026 01:00:00.000", 0, 1, ack="01/11/2026 09:00:00.000"))
    rows, missing = load(tmp_path, date(2026, 10, 30), date(2026, 10, 30), WIB)
    by_tag = {r.tag: r for r in rows}
    assert set(by_tag) == {"late", "early"}  # "next" became active the day after the range
    assert by_tag["late"].status == "normalized"  # completed from the next day's file
    assert by_tag["early"].status == "active"  # its ack is two days later: not read
    assert missing == []


def test_load_reports_missing_days_and_uses_site_days(tmp_path):
    _write(tmp_path, date(2026, 10, 31), line("a", "31/10/2026 00:30:00.000", 1, 1))  # 30 Oct 17:30 UTC
    rows, missing = load(tmp_path, date(2026, 10, 30), date(2026, 10, 31), WIB)
    assert [r.tag for r in rows] == ["a"] and missing == [date(2026, 10, 30)]
    rows, _ = load(tmp_path, date(2026, 10, 30), date(2026, 10, 30), timezone.utc)  # 17:30 UTC on the 30th
    assert [r.tag for r in rows] == ["a"]
