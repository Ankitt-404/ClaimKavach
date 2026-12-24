from datetime import datetime

from sqlalchemy import DateTime,Text, func, text
from sqlalchemy.orm import DeclarativeBase , Mapped, mapped_column

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__="users"

    id: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default=text("gen_random_uuid()::text")
    )
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str]= mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
