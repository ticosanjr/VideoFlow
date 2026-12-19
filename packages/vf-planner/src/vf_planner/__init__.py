"""vf-planner: restricted editorial LLM planner for VideoFlow Studio."""

from __future__ import annotations

__version__ = "1.0.0"

from .context_builder import (
    PlannerBrief,
    PlannerCandidate,
    PlannerError,
    PlannerWindow,
    available_b_roll_sources,
    build_brief,
    build_planner_brief,
    fetch_vault_enum,
)
from .llm_client import (
    LlmClient,
    LlmClientError,
    extract_json_object,
    llm_env_configured,
)
from .planner import (
    build_messages,
    build_repair_message,
    build_system_prompt,
    build_user_prompt,
    edit_plan_schema,
    generate_edit_plan,
    validate_plan_payload,
)

__all__ = [
    "__version__",
    "LlmClient",
    "LlmClientError",
    "PlannerBrief",
    "PlannerCandidate",
    "PlannerError",
    "PlannerWindow",
    "available_b_roll_sources",
    "build_brief",
    "build_messages",
    "build_planner_brief",
    "build_repair_message",
    "build_system_prompt",
    "build_user_prompt",
    "edit_plan_schema",
    "extract_json_object",
    "fetch_vault_enum",
    "generate_edit_plan",
    "llm_env_configured",
    "validate_plan_payload",
]
