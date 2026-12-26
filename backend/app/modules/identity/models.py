from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, event, inspect, select, update
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.common import utcnow


class Member(Base):
    __tablename__ = "members"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    nickname: Mapped[str] = mapped_column(String(80), default="温泉旅人")
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", server_default="ACTIVE", nullable=False)
    __table_args__ = (UniqueConstraint("phone", name="uq_member_phone"), CheckConstraint("member_no BETWEEN 10000001 AND 99999999", name="ck_member_no_range"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class MemberNumberSequence(Base):
    __tablename__ = "member_number_sequence"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False)


@event.listens_for(MemberNumberSequence.__table__, "after_create")
def initialize_member_numbers(table, connection, **kwargs):
    connection.execute(table.insert().values(id=1, last_number=10000000))


@event.listens_for(Member, "before_insert")
def allocate_member_number(mapper, connection, member):
    if member.member_no is not None:
        raise ValueError("会员号由服务端自动生成")
    sequence = MemberNumberSequence.__table__
    changed = connection.execute(update(sequence).where(sequence.c.id == 1, sequence.c.last_number < 99999999)
        .values(last_number=sequence.c.last_number + 1))
    if changed.rowcount != 1:
        raise ValueError("会员号序列不可用或已用尽")
    member.member_no = connection.scalar(select(sequence.c.last_number).where(sequence.c.id == 1))


@event.listens_for(Member, "before_update")
def preserve_member_number(mapper, connection, member):
    if inspect(member).attrs.member_no.history.has_changes():
        raise ValueError("会员号生成后不可修改")


class Identity(Base):
    __tablename__ = "member_identities"
    __table_args__ = (UniqueConstraint("appid", "openid", name="uq_identity_appid_openid"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    appid: Mapped[str] = mapped_column(String(64), nullable=False)
    openid: Mapped[str] = mapped_column(String(128), nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class MemberSession(Base):
    __tablename__ = "member_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    appid: Mapped[str] = mapped_column(String(64), nullable=False)
    openid: Mapped[str] = mapped_column(String(128), nullable=False)
    member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    member: Mapped[Member | None] = relationship(viewonly=True)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
