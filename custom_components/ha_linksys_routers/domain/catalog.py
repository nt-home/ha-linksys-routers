"""Product family catalog derived from the hub model number (no I/O)."""

from __future__ import annotations

from enum import StrEnum


class ProductFamily(StrEnum):
    """Linksys product family of a hub."""

    VELOP_MX = "velop_mx"
    MAX_STREAM_MR = "max_stream_mr"
    UNKNOWN = "unknown"


# Model number as reported by core/GetDeviceInfo -> (short name, full name).
# "MR73" was confirmed on a live MR7350 (firmware 1.1.7).
_KNOWN: dict[str, tuple[str, str]] = {
    "MR73": ("MR7350", "MR7350 MAX-STREAM AX1800"),
    "MR7350": ("MR7350", "MR7350 MAX-STREAM AX1800"),
}

_PREFIX_FAMILY: tuple[tuple[str, ProductFamily], ...] = (
    ("MR", ProductFamily.MAX_STREAM_MR),
    ("MX", ProductFamily.VELOP_MX),
)


def family_of(model: str) -> ProductFamily:
    """Return the product family for a model number."""
    upper = model.strip().upper()
    for prefix, family in _PREFIX_FAMILY:
        if upper.startswith(prefix):
            return family
    return ProductFamily.UNKNOWN


def short_name(model: str) -> str:
    """Return the short marketing name, or the model number when unknown."""
    return _KNOWN.get(model.strip().upper(), (model, model))[0]


def full_name(model: str) -> str:
    """Return the full marketing name, or the model number when unknown."""
    return _KNOWN.get(model.strip().upper(), (model, model))[1]
