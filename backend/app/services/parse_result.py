from dataclasses import dataclass
from typing import Literal


@dataclass
class ParseResult:
    success: bool
    zip_bytes: bytes | None
    source: Literal["local", "cloud"]
    pages_consumed: int
    error: str | None = None
