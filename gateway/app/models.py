from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String, Table, Text, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class UtcDateTime(TypeDecorator):
    """SQLite has no time zones and would silently drop them, so store UTC and always hand back aware datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError(f"datetime without a time zone: {value}")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value else None


TS = UtcDateTime()


def _now() -> datetime:
    return datetime.now(timezone.utc)

group_members = Table(
    "group_members",
    Base.metadata,
    Column("group_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("contact_id", ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True),
)

rule_groups = Table(
    "rule_groups",
    Base.metadata,
    Column("rule_id", ForeignKey("rules.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
)


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)  # E.164, e.g. +6281234567890
    active: Mapped[bool] = mapped_column(default=True)
    groups: Mapped[list["Group"]] = relationship(secondary=group_members, back_populates="members", order_by="[Group.position, Group.name]")


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    position: Mapped[int] = mapped_column(default=0)  # set on Contacts; Alarm groups shows columns in this order (ties: by name)
    members: Mapped[list[Contact]] = relationship(secondary=group_members, back_populates="groups")

    def phones(self) -> list[str]:
        return [c.phone for c in self.members if c.active]


class Rule(Base):
    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[str] = mapped_column(String(255), index=True)
    message: Mapped[str | None] = mapped_column(String(255))  # None = any message of this tag
    description: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    alarm_type: Mapped[int | None] = mapped_column(default=None)  # set by Import: tag + type find the alarm after a reword
    in_project: Mapped[bool | None] = mapped_column(default=None)  # set by Import: still defined in the MConex project?
    groups: Mapped[list[Group]] = relationship(secondary=rule_groups, order_by=[Group.position, Group.name])


STATE_LABELS = {"open": "Active", "closed": "Normal", "unrouted": "Active (no SMS)"}  # DB value -> what people see


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (UniqueConstraint("tag", "message", "raised_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("rules.id", ondelete="SET NULL"))
    rule: Mapped[Rule | None] = relationship()
    tag: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(String(255))
    value: Mapped[str] = mapped_column(String(50), default="")
    raised_at: Mapped[datetime] = mapped_column(TS)
    state: Mapped[str] = mapped_column(String(10), index=True)  # open | closed | unrouted
    normalized_at: Mapped[datetime | None] = mapped_column(TS)
    repeats_sent: Mapped[int] = mapped_column(default=0)
    last_notified_at: Mapped[datetime | None] = mapped_column(TS)
    next_action_at: Mapped[datetime | None] = mapped_column(TS, index=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=_now)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), index=True)  # queued | sent | failed
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(TS)
    legacy_id: Mapped[int | None] = mapped_column(unique=True, index=True)  # Gammu ID of an SMS imported from the 2012 gateway


class FileOffset(Base):
    __tablename__ = "file_offsets"
    file_name: Mapped[str] = mapped_column(String(50), primary_key=True)
    byte_offset: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(TS, default=_now, onupdate=_now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="admin")  # admin | superadmin (only superadmin opens Settings)
