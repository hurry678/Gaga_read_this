"""Exception types for the agent question planner."""
from __future__ import annotations


class QuestionAgentError(Exception):
    """Base error for the pre-layer."""


class ManifestError(QuestionAgentError):
    """The target manifest is missing or structurally invalid."""


class SchemaError(QuestionAgentError):
    """A generated artifact failed deterministic schema validation."""


class LLMUnavailable(QuestionAgentError):
    """No planner LLM is configured or the endpoint failed."""


class LLMResponseError(QuestionAgentError):
    """The planner LLM returned content that could not be parsed as JSON."""
