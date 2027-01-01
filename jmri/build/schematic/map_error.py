"""MapError, the one error of the schematic's band, block-override and direction files (plan_bands, block_override_rows,
plan_directions) and of the device map builders over them, which raise it or a subclass."""

from __future__ import annotations


class MapError(RuntimeError):
    """A plan, a hand list or a rule's input that the device map cannot be built from; the text names what and where."""
