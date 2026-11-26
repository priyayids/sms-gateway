"""Read alarm definitions from an MConex project's tag database (<project>/Database/tagl.txt).

Same source the legacy gateway's "Alarm Group → Import" used. Layout (verified on DJP, MConex 2020):

    #3|rT2|0|2| |Temp Sensor Server Room 2|1|0| |        tag: id | name | array size | type | | description
    #Alarm
    <[0]>|3|1|1|0.000000|0.000000| | | | | |2|2|0|1|0|T2 Hi Alarm DC lama|a|27.000000|4|0|1|0|T2 Lo ...|a|17.000000|

On an alarm line, field 11 is the number of alarms; each alarm is then 7 fields:
type (1 HiHi, 2 Hi, 4 Lo, 8 LoLo, 16 Rate, 32 Dev+, 64 Dev-) | priority | group | ? | message | selection | limit.
"""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AlarmDef:
    tag: str
    message: str
    description: str
    kind: int = 0  # alarm type (2 Hi, 4 Lo, ...): one per tag, so tag + kind identifies the alarm when its message is reworded


def tag_file(project: Path) -> Path:
    return project / "Database" / "tagl.txt"


def parse(text: str) -> list[AlarmDef]:
    defs: list[AlarmDef] = []
    tag = desc = ""
    array = False
    section = ""
    for line in text.splitlines():
        if line.startswith("#") and line[1:2].isdigit():
            f = line.split("|")
            tag, desc, array = f[1].strip(), (f[5].strip() if len(f) > 5 else ""), f[2].strip() not in ("", "0")
            section = ""
        elif line.startswith("#"):
            section = line.strip()
        elif section == "#Alarm" and line.startswith("<["):
            f = line.split("|")
            if len(f) < 12 or not f[11].strip().isdigit():
                continue
            # shortcut: array tags are named tag[i] (no array alarms in DJP to verify); check when one appears
            name = f"{tag}[{f[0][2:-2]}]" if array else tag
            for n in range(int(f[11])):
                b = f[12 + 7 * n: 19 + 7 * n]
                if len(b) < 7 or not b[4].strip():
                    continue
                defs.append(AlarmDef(name, b[4].strip(), desc, int(b[0]) if b[0].strip().isdigit() else 0))
    return defs


def read_alarm_defs(project: Path) -> list[AlarmDef]:
    raw = tag_file(project).read_bytes()
    text = raw.decode("utf-16") if raw[:2] == b"\xff\xfe" else raw.decode("utf-8-sig", errors="replace")
    return parse(text)
