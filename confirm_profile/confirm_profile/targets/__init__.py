"""Target adapters used by the automated runner."""
from .mock import MockTarget
from .openai_compat import OpenAICompatibleTarget
from .stdio import StdioTarget

__all__ = ["MockTarget", "OpenAICompatibleTarget", "StdioTarget"]
