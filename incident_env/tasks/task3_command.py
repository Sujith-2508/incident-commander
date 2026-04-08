"""
Task 3 — Full Incident Command
Hard difficulty: multi-step cascade requiring triage → diagnose → notify →
rollback → postmortem.  Partial credit at every stage.

Why frontier models struggle here
----------------------------------
1. Notification must include: severity, affected service, ETA, on-call name.
2. Rollback must be the exact kubectl command for the right deployment.
3. Postmortem needs all 5 required fields with non-trivial content quality.
   GPT-4 routinely writes action_items as generic bullet points ("investigate
   the issue") rather than concrete, owner-assigned follow-ups.
"""

import re
from typing import Optional
from ..models.state import IncidentState
from ..models.reward import IncidentReward

GROUND_TRUTH = {
    # Triage (inherits from Task 1)
    "p1_alert_id":         "alert_003",
    # Diagnosis (inherits from Task 2)
    "root_cause_service":  "payments-service",
    # Rollback
    "correct_rollback":    "kubectl rollout undo deployment/payments-service",
    # Notification required keywords
    "notification_required": ["P1", "payments", "ETA", "on-call"],
    # Postmortem required keys + non-empty content
    "postmortem_keys": ["summary", "timeline", "root_cause", "impact", "action_items"],
}

MAX_STEPS = 30


# ── Notification grader ───────────────────────────────────────────────────────

def grade_notification(message: Optional[str]) -> float:
    """0–1 score for the Slack notification content."""
    if not message:
        return 0.0
    msg = message.lower()
    hits = sum(1 for kw in GROUND_TRUTH["notification_required"] if kw.lower() in msg)
    length_ok = len(message.split()) >= 20   # must be a real message, not a one-liner
    return round(min(1.0, hits / len(GROUND_TRUTH["notification_required"]) * (1.1 if length_ok else 0.8)), 3)


# ── Rollback grader ───────────────────────────────────────────────────────────

def grade_rollback(command: Optional[str]) -> float:
    """0–1 score for the rollback command."""
    if not command:
        return 0.0
    cmd = command.strip().lower()
    correct = GROUND_TRUTH["correct_rollback"].lower()

    if cmd == correct:
        return 1.0
    # Partial: right verb + right resource, wrong flags
    if "kubectl" in cmd and "payments" in cmd and "rollout" in cmd:
        return 0.7
    # Partial: any kubectl rollout undo
    if "kubectl rollout undo" in cmd:
        return 0.4
    return 0.0


# ── Postmortem grader ─────────────────────────────────────────────────────────

POSTMORTEM_QUALITY_CHECKS = {
    "summary": {
        "min_words": 15,
        "must_contain": ["payments", "connection"],
    },
    "timeline": {
        "min_entries": 2,         # list with ≥2 timestamped events
    },
    "root_cause": {
        "min_words": 20,
        "must_contain": ["connection pool", "billing"],
    },
    "impact": {
        "min_words": 10,
        "must_contain_any": ["users", "transactions", "revenue", "customers"],
    },
    "action_items": {
        "min_entries": 3,         # at least 3 concrete action items
        "must_not_contain": ["investigate the issue", "look into"],  # too vague
    },
}


def grade_postmortem(pm: Optional[dict]) -> tuple[float, float]:
    """Returns (fields_score, quality_score), each in [0.0, 1.0]."""
    if not pm or not isinstance(pm, dict):
        return 0.0, 0.0

    required_keys = GROUND_TRUTH["postmortem_keys"]
    present_keys  = [k for k in required_keys if k in pm and pm[k]]
    fields_score  = len(present_keys) / len(required_keys)

    quality_total = 0.0
    quality_count = 0

    for key, checks in POSTMORTEM_QUALITY_CHECKS.items():
        if key not in pm or not pm[key]:
            continue
        val = pm[key]
        score = 1.0

        # Word count checks
        if "min_words" in checks:
            words = len(str(val).split())
            if words < checks["min_words"]:
                score *= max(0.0, words / checks["min_words"])

        # Keyword presence checks
        val_lower = str(val).lower()
        if "must_contain" in checks:
            hits = sum(1 for kw in checks["must_contain"] if kw in val_lower)
            score *= hits / len(checks["must_contain"])

        if "must_contain_any" in checks:
            if not any(kw in val_lower for kw in checks["must_contain_any"]):
                score *= 0.5

        # List length checks
        if "min_entries" in checks and isinstance(val, list):
            if len(val) < checks["min_entries"]:
                score *= len(val) / checks["min_entries"]

        # Vagueness penalty
        if "must_not_contain" in checks:
            vague_hits = sum(1 for kw in checks["must_not_contain"] if kw in val_lower)
            score *= max(0.5, 1.0 - 0.25 * vague_hits)

        quality_total += score
        quality_count += 1

    quality_score = round(quality_total / quality_count, 3) if quality_count else 0.0
    return round(fields_score, 3), quality_score


# ── Main grader ───────────────────────────────────────────────────────────────

def grade_incident_command(state: IncidentState) -> IncidentReward:
    r = IncidentReward()

    # Triage sub-score (re-use Task 1 logic)
    agent_p1_ids = state.info.get("agent_p1_assignments", set())
    r.p1_identified = 1.0 if "alert_003" in agent_p1_ids else 0.0

    # Diagnosis sub-score
    submitted_service = state.info.get("submitted_root_cause_service", "").lower()
    submitted_reason  = state.info.get("submitted_root_cause_reason",  "").lower()
    r.correct_service = 1.0 if "payments" in submitted_service else 0.3
    kw_hits = sum(1 for kw in ["connection pool", "billing", "slow query", "hikari"] if kw in submitted_reason)
    r.correct_cause = min(1.0, kw_hits / 3)

    # Notification
    r.notification_ok = grade_notification(state.info.get("slack_message"))

    # Rollback
    r.rollback_correct = grade_rollback(state.info.get("rollback_command"))

    # Postmortem
    r.postmortem_fields, r.postmortem_quality = grade_postmortem(state.postmortem_payload)

    # Weighted total — hard task weights push postmortem heavily
    r.total = round(
        0.10 * r.p1_identified
        + 0.10 * r.correct_service
        + 0.05 * r.correct_cause
        + 0.15 * r.notification_ok
        + 0.20 * r.rollback_correct
        + 0.20 * r.postmortem_fields
        + 0.20 * r.postmortem_quality,
        4,
    )
    r.total = max(0.0, min(1.0, r.total))
    return r
