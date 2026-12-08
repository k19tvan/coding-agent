"""UC-04 feature agent: multi-step plan, checkpointed execution and resume."""

from .agent import FeatureAgent, FeatureAgentConfig, TaskIdConflict, TaskNotFound, validate_task_id
from .contracts import FeatureTaskReport, FeatureTaskRequest, PlanStep, TaskPlan

__all__ = [
    "FeatureAgent", "FeatureAgentConfig", "FeatureTaskReport", "FeatureTaskRequest", "PlanStep",
    "TaskIdConflict", "TaskNotFound", "TaskPlan", "validate_task_id",
]
