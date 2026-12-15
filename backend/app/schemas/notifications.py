from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: int
    notification_type: Literal["maintenance", "billing", "allocation"]
    title: str
    message: str
    related_entity_type: str | None
    related_entity_id: int | None
    created_at: datetime
    is_read: bool
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    page: int
    page_size: int
    pages: int


class UnreadNotificationCount(BaseModel):
    unread_count: int


class ReadAllNotificationsResult(BaseModel):
    updated_count: int
