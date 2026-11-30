"""Errors shared across the package."""


class ConfigError(Exception):
    """A rules, state or config file is missing, unreadable or invalid."""


class BridgeError(Exception):
    """The Outlook bridge failed, timed out or sent a malformed reply."""


class OutlookUnavailable(Exception):  # noqa: N818 - the name the issue fixes
    """Outlook is not running or not reachable through the bridge."""
