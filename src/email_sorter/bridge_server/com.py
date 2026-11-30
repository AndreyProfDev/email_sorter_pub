"""The only module that touches Outlook's COM; no Linux test runs it."""

from typing import Any

import pywintypes  # pyright: ignore[reportMissingModuleSource]
import win32com.client  # pyright: ignore[reportMissingModuleSource]

com_error = pywintypes.com_error


def attach() -> Any:  # noqa: ANN401
    """Attach to the running Outlook and return its MAPI namespace; never starts Outlook."""
    outlook = win32com.client.GetActiveObject("Outlook.Application")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return outlook.GetNamespace("MAPI")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
