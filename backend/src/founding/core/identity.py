"""Identity: the Org tenant boundary. Authentication and permissions are added in slice 2."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from founding.core.db import Base, IdMixin, TimestampMixin


class Org(IdMixin, TimestampMixin, Base):
    __tablename__ = "orgs"

    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
