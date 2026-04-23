class HeatWatchError(Exception):
    """Base class for all domain-specific errors."""


class ConfigurationError(HeatWatchError):
    """Raised when configuration is missing or inconsistent."""


class EmptySearchError(HeatWatchError):
    """Raised when STAC discovery returns no items."""


class MissingVariableError(HeatWatchError):
    """Raised when a required variable cannot be found."""


class MissingCRSError(HeatWatchError):
    """Raised when a dataset does not expose a CRS."""


class NoDataInPolygonError(HeatWatchError):
    """Raised when a polygon does not intersect valid raster cells."""
