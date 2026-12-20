from collections.abc import AsyncIterator
from typing import Protocol


class Filtered(Exception):
    """Mixed into a ModelError when the provider's content moderation rejected the request."""


class ModelError(Exception):
    """The provider could not produce a reply. The message is safe to show to users."""


class ModelProvider(Protocol):
    def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        """Yield the reply to `messages` as text chunks. Raises ModelError."""
        ...


class ContentFiltered(ModelError, Filtered):
    pass
