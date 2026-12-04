from datetime import datetime, timedelta, timezone

from app.alarm_file import end_offset, file_name, parse_line, read_new
from conftest import SAMPLES

WIB = timezone(timedelta(hours=7))


def test_windows_utf16_sample():
    events, off = read_new(SAMPLES / "al261029_windows_utf16.alh", 0)
    assert len(events) == 323
    assert off == (SAMPLES / "al261029_windows_utf16.alh").stat().st_size
    e = events[0]
    assert (e.tag, e.message, e.kind) == ("rH6", "H6 Hi Alarm DC lama", "raised")
    assert e.raised_at == datetime(2026, 10, 29, 13, 22, 43, 694000, tzinfo=WIB)
    kinds = {k: sum(ev.kind == k for ev in events) for k in ("raised", "acked", "normalized")}
    assert kinds == {"raised": 313, "acked": 4, "normalized": 6}


def test_linux_utf8_sample():
    events, _ = read_new(SAMPLES / "al261030_linux_utf8.alh", 0)
    assert len(events) == 858
    norm = next(e for e in events if e.kind == "normalized")
    assert norm.normalized_at is not None and norm.normalized_at >= norm.raised_at


def test_legacy_2012_sample():
    events, _ = read_new(SAMPLES / "al120823_legacy2012_utf16.alh", 0)
    assert [e.kind for e in events[:3]] == ["raised", "raised", "normalized"]
    assert len(events) == 17 and sum(e.kind == "acked" for e in events) == 4
    assert events[0].raised_at.utcoffset() == timedelta(hours=8)  # bias -480


def test_acked_line():
    line = ("005|29/10/2026|14:37:08.007|rT2|T2 Hi Alarm DC lama|0|1|28.000000|1|0|a|2|1|          |            |"
            "29/10/2026|14:37:12.270|support| |support|PC|28.000000|-420|0|49:0:0:2| ||")
    e = parse_line(line)
    assert e.kind == "acked" and e.raised_at == datetime(2026, 10, 29, 14, 37, 8, 7000, tzinfo=WIB)
    assert parse_line("Alarm Summary") is None and parse_line("") is None


def test_tail_partial_lines_utf16(tmp_path):
    src = (SAMPLES / "al261029_windows_utf16.alh").read_bytes()
    lines = src.split(b"\n\x00")
    f = tmp_path / "al261029.alh"
    # write header + 2 lines + half of the 3rd line
    part = b"\n\x00".join(lines[:4]) + b"\n\x00"
    f.write_bytes(part + lines[4][:21])
    events, off = read_new(f, 0)
    assert len(events) == 2 and off == len(part)
    f.write_bytes(part + lines[4] + b"\n\x00")  # rest of the line arrives
    events, off2 = read_new(f, off)
    assert len(events) == 1 and events[0] == read_new(SAMPLES / "al261029_windows_utf16.alh", 0)[0][2]
    assert read_new(f, off2) == ([], off2)


def test_end_offset_and_truncation(tmp_path):
    f = tmp_path / "x.alh"
    f.write_bytes((SAMPLES / "al261030_linux_utf8.alh").read_bytes())
    end = end_offset(f)
    assert read_new(f, end) == ([], end)
    f.write_bytes(b"\xef\xbb\xbfAlarm Summary\n")  # file replaced by a shorter one → start over
    assert read_new(f, end) == ([], f.stat().st_size)


def test_fast_time_parsing_matches_strptime():
    from app.alarm_file import _ts
    for d, t in (("29/10/2026", "14:37:08.007"), ("01/02/2012", "00:00:00"), ("31/12/2026", "23:59:59.9"),
                 ("05/06/2026", "07:08:09.123456"), ("05/06/2026", " 07:08:09.5 ")):
        fmt = "%d/%m/%Y %H:%M:%S.%f" if "." in t else "%d/%m/%Y %H:%M:%S"
        assert _ts(d, t, WIB) == datetime.strptime(f"{d} {t.strip()}", fmt).replace(tzinfo=WIB), (d, t)
    assert _ts("", "10:00:00", WIB) is None and _ts("1/2/2026", "1:02:03", WIB) == datetime(2026, 2, 1, 1, 2, 3, tzinfo=WIB)


def test_file_name():
    assert file_name(datetime(2026, 10, 30).date()) == "al261030.alh"
