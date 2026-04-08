from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field

from .observation import Alert, LogEntry, Metric


class IncidentState(BaseModel):
    """
    Full internal state of the environment (NOT exposed to the agent directly).
    The server uses this to compute observations and score actions.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    task_id:   str
    step:      int = 0
    max_steps: int = 20
    done:      bool = False

    # Ground truth — hidden from agent
    ground_truth_p1_alert_id:    Optional[str] = None
    ground_truth_root_cause:     Optional[str] = None
    ground_truth_root_cause_exp: Optional[str] = None
    correct_rollback_command:    Optional[str] = None
    required_postmortem_keys:    List[str] = Field(
        default_factory=lambda: ["summary", "timeline", "root_cause", "impact", "action_items"]
    )

    # All alerts (agent sees active_alerts only — a filtered view)
    all_alerts:       List[Alert] = Field(default_factory=list)
    dismissed_alerts: List[str]   = Field(default_factory=list)   # alert_ids
    duplicate_alerts: List[str]   = Field(default_factory=list)   # alert_ids

    # Available logs and metrics (full truth; agent gets slices on query)
    available_logs:    List[LogEntry]  = Field(default_factory=list)
    available_metrics: Dict[str, Any]  = Field(default_factory=dict)

    # Queries the agent has already made
    queried_log_terms: List[str] = Field(default_factory=list)
    queried_metrics:   List[str] = Field(default_factory=list)

    # Task 3 progress flags
    notification_sent:  bool = False
    rollback_executed:  bool = False
    postmortem_written: bool = False
    postmortem_payload: Optional[dict] = None

    # Cumulative reward tracking
    cumulative_reward: float = 0.0

    # Mutable scratch-pad for action handlers (e.g. agent_p1_assignments)
    info: Dict[str, Any] = Field(default_factory=dict)
