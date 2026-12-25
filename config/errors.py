"""Errors raised while loading configuration documents."""


class ConfigError(Exception):
    """Configuration parsing or reference resolution failed."""


class ConfigValidationError(ConfigError):
    """Configuration imports or referenced files are invalid."""
