"""What CUSTOMERS may see. Deliberately small: no AI analysis, drafts, routing or
internal notes, only their own ticket status and the replies actually sent to them."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class PublicReply(BaseModel):
    body: str
    sent_at: datetime


class PublicTicket(BaseModel):
    id: uuid.UUID
    subject: str
    status: str           # customer-friendly wording, not the internal status
    created_at: datetime
    replies: list[PublicReply]
