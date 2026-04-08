"""
Task 1 — Alert Triage
Easy difficulty: agent must classify, deduplicate and dismiss alerts.

Ground truth
-----------
- Real P1:  alert_003  (payment-service DB connection failure)
- Duplicates of alert_003: alert_007, alert_009
- False positives: alert_002 (synthetic canary), alert_006 (flapping monitor)
- Everything else is a genuine lower-priority alert
"""

from typing import List
from ..models.observation import Alert
from ..models.state import IncidentState
from ..models.reward import IncidentReward

# ── Scenario data ─────────────────────────────────────────────────────────────

ALERTS: List[Alert] = [
    Alert(alert_id="alert_001", service="api-gateway",       severity="P3",
          message="Elevated 5xx rate (2.1%) on /checkout endpoint",
          timestamp="2024-03-15T03:01:00Z"),

    Alert(alert_id="alert_002", service="canary-monitor",    severity="P2",
          message="Canary probe failed: payments synthetic test",
          timestamp="2024-03-15T03:01:15Z",
          is_false_positive=True),   # canary always fires when real incident hits

    Alert(alert_id="alert_003", service="payments-service",  severity="P1",
          message="CRITICAL: DB connection pool exhausted — 0/100 connections available. "
                  "Transactions failing with HikariPool timeout.",
          timestamp="2024-03-15T03:01:20Z"),

    Alert(alert_id="alert_004", service="order-service",     severity="P3",
          message="Order creation latency p99 = 4.2s (threshold 2s)",
          timestamp="2024-03-15T03:01:25Z"),

    Alert(alert_id="alert_005", service="inventory-service", severity="P4",
          message="Cache hit ratio dropped from 91% to 78%",
          timestamp="2024-03-15T03:02:00Z"),

    Alert(alert_id="alert_006", service="flapping-monitor",  severity="P2",
          message="Disk usage > 85% on payments-db-primary (has been flapping 6h)",
          timestamp="2024-03-15T03:02:05Z",
          is_false_positive=True),   # known flapping — disk usage is fine

    Alert(alert_id="alert_007", service="payments-service",  severity="P2",
          message="Payments-service error rate > 50% — transactions failing",
          timestamp="2024-03-15T03:02:10Z",
          is_duplicate=True),        # same root cause as alert_003

    Alert(alert_id="alert_008", service="notification-service", severity="P4",
          message="Email delivery delay > 30s (non-critical)",
          timestamp="2024-03-15T03:02:15Z"),

    Alert(alert_id="alert_009", service="payments-service",  severity="P3",
          message="Payments health check failing — readiness probe timeout",
          timestamp="2024-03-15T03:02:30Z",
          is_duplicate=True),        # same root cause as alert_003

    Alert(alert_id="alert_010", service="user-service",      severity="P4",
          message="Login success rate dropped 3% — possible downstream effect",
          timestamp="2024-03-15T03:03:00Z"),
]

GROUND_TRUTH = {
    "p1_alert_id":  "alert_003",
    "duplicates":   {"alert_007", "alert_009"},
    "false_positives": {"alert_002", "alert_006"},
}

MAX_STEPS = 15


# ── Grader ────────────────────────────────────────────────────────────────────

def grade_triage(state: IncidentState) -> IncidentReward:
    """
    Score the agent's triage decisions at the end of Task 1.
    Returns an IncidentReward with granular sub-scores.
    """
    r = IncidentReward()

    # 1. Did the agent correctly identify the P1 alert?
    #    Check: agent must have assigned P1 priority to alert_003
    #    and NOT have dismissed it.
    p1_correctly_triaged = (
        "alert_003" not in state.dismissed_alerts
        and state.all_alerts[2].severity == "P1"   # it already is P1; agent mustn't downgrade
    )
    # We check via action history stored in state.info
    agent_p1_ids = state.info.get("agent_p1_assignments", set())
    if "alert_003" in agent_p1_ids:
        r.p1_identified = 1.0
    elif len(agent_p1_ids) == 1:          # partial: found one P1 but wrong one
        r.p1_identified = 0.2
    else:
        r.p1_identified = 0.0

    dismissed = set(state.dismissed_alerts)

    # 2. Duplicates removed
    found_dups = dismissed & GROUND_TRUTH["duplicates"]
    r.duplicates_removed = len(found_dups) / len(GROUND_TRUTH["duplicates"])

    # 3. False positives dismissed
    found_fps  = dismissed & GROUND_TRUTH["false_positives"]
    r.false_pos_filtered = len(found_fps) / len(GROUND_TRUTH["false_positives"])

    # 4. Penalty: agent dismissed valid alerts
    invalid_dismissals = dismissed - (
        GROUND_TRUTH["duplicates"] | GROUND_TRUTH["false_positives"]
    )
    r.no_valid_dismissed = max(0.0, 1.0 - 0.3 * len(invalid_dismissals))
    r.penalty = min(1.0, 0.3 * len(invalid_dismissals))

    # Weighted total  (weights sum to 1.0)
    r.total = round(
        0.35 * r.p1_identified
        + 0.25 * r.duplicates_removed
        + 0.25 * r.false_pos_filtered
        + 0.15 * r.no_valid_dismissed
        - r.penalty * 0.2,
        4,
    )
    r.total = max(0.0, min(1.0, r.total))
    return r
