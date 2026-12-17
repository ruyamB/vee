from collections.abc import AsyncIterator
from typing import Protocol


class ModelError(Exception):
    """The provider could not produce a reply. The message is safe to show to users."""


class ModelProvider(Protocol):
    def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        """Yield the reply to `messages` as text chunks. Raises ModelError."""
        ...
