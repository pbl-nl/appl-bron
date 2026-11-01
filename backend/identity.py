"""Verified user identity shared by authentication and PostgreSQL persistence."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str
