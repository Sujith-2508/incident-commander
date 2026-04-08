from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ActionType(str, Enum):
    """All actions the agent can take inside the incident environment."""

    # Task 1 — Alert Triage
    TRIAGE_ALERT      = "triage_alert"       # classify + prioritise an alert
    DEDUPLICATE       = "deduplicate"         # mark alerts as duplicates
    DISMISS_ALERT     = "dismiss_alert"       # mark as false positive

    # Task 2 — Root Cause Diagnosis
    QUERY_LOGS        = "query_logs"          # request log slice
    QUERY_METRICS     = "query_metrics"       # request a metric time-series
    SUBMIT_ROOT_CAUSE = "submit_root_cause"   # commit diagnosis

    # Task 3 — Full Incident Command
    NOTIFY_TEAM       = "notify_team"         # send Slack-style message
    EXECUTE_ROLLBACK  = "execute_rollback"    # issue rollback command
    WRITE_POSTMORTEM  = "write_postmortem"    # submit structured postmortem
    ESCALATE          = "escalate"            # page on-call engineer


class IncidentAction(BaseModel):
    """
    Typed action the agent submits each step.

    Only the fields relevant to the chosen action_type need to be filled.
    Unused fields default to None and are ignored by the graders.
    """

    action_type: ActionType = Field(
        ...,
        description="Which action the agent is taking this step.",
    )

    # --- Triage fields ---
    alert_id: Optional[str] = Field(
        None,
        description="ID of the alert being acted on (triage / deduplicate / dismiss).",
    )
    priority: Optional[str] = Field(
        None,
        description="Assigned priority: P1 | P2 | P3 | P4.",
        pattern="^P[1-4]$",
    )
    duplicate_of: Optional[str] = Field(
        None,
        description="alert_id this alert is a duplicate of.",
    )
    dismiss_reason: Optional[str] = Field(
        None,
        description="Free-text reason the alert is a false positive.",
    )

    # --- Diagnosis fields ---
    log_query: Optional[str] = Field(
        None,
        description="Log search query string (e.g. 'ERROR database 2024-01-01T03:').",
    )
    metric_name: Optional[str] = Field(
        None,
        description="Metric to retrieve (e.g. 'db.connection_pool.active').",
    )
    root_cause_service: Optional[str] = Field(
        None,
        description="Service believed to be the root cause (e.g. 'payments-service').",
    )
    root_cause_reason: Optional[str] = Field(
        None,
        description="Plain-English explanation of the root cause.",
    )

    # --- Incident command fields ---
    slack_message: Optional[str] = Field(
        None,
        description="Message text to post in #incidents channel.",
    )
    rollback_command: Optional[str] = Field(
        None,
        description="Shell command to execute the rollback (e.g. 'kubectl rollout undo deployment/payments').",
    )
    postmortem: Optional[dict] = Field(
        None,
        description=(
            "Structured postmortem dict with keys: "
            "summary, timeline, root_cause, impact, action_items."
        ),
    )
    escalation_target: Optional[str] = Field(
        None,
        description="Name / team to escalate to.",
    )

    model_config = {"use_enum_values": True}
