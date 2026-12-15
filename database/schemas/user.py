from datetime import datetime
from sqlalchemy.orm import Mapped,mapped_column
from database.session import Base
from sqlalchemy import DateTime,func

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True,index=True)
    full_name: Mapped[str] = mapped_column()
    is_active: Mapped[bool] = mapped_column(default=True)
    hashed_password:Mapped[str] = mapped_column()
    role:Mapped[str] = mapped_column(
        default="user"
    )
    created_at:Mapped[datetime]= mapped_column(
        DateTime(timezone=True),server_default=func.now(),nullable=False
    )
