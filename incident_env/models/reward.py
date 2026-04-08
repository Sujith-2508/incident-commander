from pydantic import BaseModel, Field


class IncidentReward(BaseModel):
    """
    Granular reward breakdown so judges can see EXACTLY what the agent earned.
    All sub-scores are in [0.0, 1.0]; total is their weighted sum (also [0.0, 1.0]).
    """

    total: float = Field(0.0, ge=0.0, le=1.0)

    # Task 1 sub-scores
    p1_identified:      float = Field(0.0, ge=0.0, le=1.0, description="Correct P1 alert found.")
    duplicates_removed: float = Field(0.0, ge=0.0, le=1.0, description="All duplicates marked.")
    false_pos_filtered: float = Field(0.0, ge=0.0, le=1.0, description="False positives dismissed.")
    no_valid_dismissed: float = Field(0.0, ge=0.0, le=1.0, description="No valid alerts wrongly dismissed.")

    # Task 2 sub-scores
    correct_service:    float = Field(0.0, ge=0.0, le=1.0, description="Right service identified.")
    correct_cause:      float = Field(0.0, ge=0.0, le=1.0, description="Root cause explanation correct.")
    evidence_used:      float = Field(0.0, ge=0.0, le=1.0, description="Agent queried relevant logs/metrics.")

    # Task 3 sub-scores
    notification_ok:    float = Field(0.0, ge=0.0, le=1.0, description="Slack message has required fields.")
    rollback_correct:   float = Field(0.0, ge=0.0, le=1.0, description="Correct rollback command issued.")
    postmortem_fields:  float = Field(0.0, ge=0.0, le=1.0, description="Postmortem has all 5 required fields.")
    postmortem_quality: float = Field(0.0, ge=0.0, le=1.0, description="Postmortem content quality score.")

    penalty: float = Field(0.0, ge=0.0, le=1.0, description="Deductions for wrong actions.")
