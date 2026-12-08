
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Register models with SQLAlchemy metadata.
from app.db import models  # noqa: E402, F401
