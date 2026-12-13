from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class MaintenanceRequest(Base):
    __tablename__ = "maintenance_requests"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Electrical', 'Plumbing', 'Cleaning', 'Furniture', 'Internet', 'Other')",
            name="ck_maintenance_requests_category",
        ),
        CheckConstraint(
            "priority IN ('Low', 'Medium', 'High', 'Urgent')",
            name="ck_maintenance_requests_priority",
        ),
        CheckConstraint(
            "status IN ('Open', 'Assigned', 'In Progress', 'Resolved', 'Closed')",
            name="ck_maintenance_requests_status",
        ),
        Index("ix_maintenance_requests_category", "category"),
        Index("ix_maintenance_requests_priority", "priority"),
        Index("ix_maintenance_requests_status", "status"),
        Index("ix_maintenance_requests_reported_at", "reported_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="Medium", server_default="Medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Open", server_default="Open")
    reported_by: Mapped[int] = mapped_column(
        ForeignKey("resident_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    room_id: Mapped[int | None] = mapped_column(
        ForeignKey("rooms.id", ondelete="RESTRICT"), index=True
    )
    bed_id: Mapped[int | None] = mapped_column(
        ForeignKey("beds.id", ondelete="RESTRICT"), index=True
    )
    assigned_to: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    reporter = relationship("ResidentProfile")
    building = relationship("Building")
    room = relationship("Room")
    bed = relationship("Bed")
    assignee = relationship("User", foreign_keys=[assigned_to])
    history: Mapped[list["MaintenanceEvent"]] = relationship(
        back_populates="request", order_by="MaintenanceEvent.created_at", lazy="selectin"
    )


class MaintenanceEvent(Base):
    __tablename__ = "maintenance_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('Created', 'Details Updated', 'Assigned', 'Status Changed')",
            name="ck_maintenance_events_event_type",
        ),
        Index("ix_maintenance_events_request_id_created_at", "request_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("maintenance_requests.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    changed_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    request: Mapped[MaintenanceRequest] = relationship(back_populates="history")
    actor = relationship("User", foreign_keys=[changed_by])
