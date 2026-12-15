"""Shared exception types."""


class LoadError(Exception):
    """A load cannot proceed (bad input, duplicate load, ...). Nothing was written."""
