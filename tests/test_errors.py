from email_sorter.errors import BridgeError, ConfigError, OutlookUnavailable


def test_bridge_errors_are_distinct_exceptions() -> None:
    assert issubclass(BridgeError, Exception)
    assert issubclass(OutlookUnavailable, Exception)
    assert not issubclass(BridgeError, ConfigError)
    assert not issubclass(OutlookUnavailable, BridgeError)
