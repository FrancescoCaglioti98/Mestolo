"""Settings table (PIANO.md §3, "Impostazioni"): key/value, the value as JSON.

Read and write the settings only through ``app.services.settings``, which knows
the keys, their types and their defaults. Secrets never go here (Bring!
credentials live only in environment variables).
"""

from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


class Setting(SQLModel, table=True):
    __tablename__ = "setting"

    key: str = Field(primary_key=True)
    value: Any = Field(sa_column=Column(JSON, nullable=False))
