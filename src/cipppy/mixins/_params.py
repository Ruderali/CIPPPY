"""Shared query-parameter helpers for mixins."""

from typing import Optional, Sequence, Union

StrOrList = Union[str, Sequence[str]]


def join_values(value: Optional[StrOrList]) -> Optional[str]:
    """CIPP accepts comma-delimited strings for multi-value params. None/empty -> None."""
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    joined = ",".join(v for v in value if v)
    return joined or None
