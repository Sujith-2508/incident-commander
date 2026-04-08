from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class Alert(BaseModel):
    alert_id:    str
    service:     str
    severity:    str          # P1 | P2 | P3 | P4
    message:     str
    timestamp:   str
    is_duplicate: bool = False
    is_false_positive: bool = False


class LogEntry(BaseModel):
    timestamp: str
    level:     str            # ERROR | WARN | INFO
    service:   str
    message:   str


class Metric(BaseModel):
    name:       str
    timestamps: List[str]
    values:     List[float]
    unit:       str           # e.g. "ms" | "%" | "connections"


class IncidentObservation(BaseModel):
    """
    Everything the agent can see at the current step.

    The environment reveals data progressively — early steps show alerts,
    later steps unlock logs and metrics as the agent queries them.
    """

    task_id: str = Field(
        ...,
        description="Which task is active: 'alert_triage' | 'root_cause' | 'incident_command'.",
    )
    step: int = Field(
        ...,
        description="Current step number within the episode.",
    )
    max_steps: int = Field(
        ...,
        description="Maximum steps allowed for this task.",
    )

    # Always present
    active_alerts: List[Alert] = Field(
        default_factory=list,
        description="Alerts currently visible to the agent.",
    )
    incident_summary: Optional[str] = Field(
        None,
        description="High-level description of what is happening.",
    )

    # Unlocked by QUERY_LOGS
    log_entries: List[LogEntry] = Field(
        default_factory=list,
        description="Log lines returned by the last QUERY_LOGS action.",
    )

    # Unlocked by QUERY_METRICS
    metrics: List[Metric] = Field(
        default_factory=list,
        description="Metric time-series returned by the last QUERY_METRICS action.",
    )

    # Feedback from the environment after each action
    last_action_result: Optional[str] = Field(
        None,
        description="Human-readable feedback on the agent's last action.",
    )
    last_action_reward: float = Field(
        0.0,
        description="Reward earned by the last action.",
    )

    # Task 3 — tracking progress
    notification_sent:  bool = False
    rollback_executed:  bool = False
    postmortem_written: bool = False

    # Meta
    done: bool = False
    info: Dict[str, Any] = Field(default_factory=dict)
