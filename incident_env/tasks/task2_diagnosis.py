"""
Task 2 — Root Cause Diagnosis
Medium difficulty: agent must query logs and metrics to find the real culprit
among three planted red herrings.

Ground truth
-----------
Root cause: payments-service — HikariCP connection pool exhausted because
a slow query in the billing module holds connections open indefinitely.

Red herrings
-----------
1. api-gateway shows elevated latency  → downstream effect, not root cause
2. order-service shows DB query spikes → also downstream
3. Disk usage on payments-db-primary   → flapping false positive (Task 1)
"""

from typing import Dict, List, Any
from ..models.observation import LogEntry, Metric
from ..models.state import IncidentState
from ..models.reward import IncidentReward

# ── Log data (agent unlocks slices via QUERY_LOGS) ───────────────────────────

ALL_LOGS: List[LogEntry] = [
    # payments-service — the real evidence
    LogEntry(timestamp="2024-03-15T03:00:45Z", level="WARN",  service="payments-service",
             message="HikariPool: connection acquisition timeout after 30000ms"),
    LogEntry(timestamp="2024-03-15T03:00:52Z", level="ERROR", service="payments-service",
             message="Unable to acquire JDBC connection from pool — pool size: 100, active: 100, idle: 0"),
    LogEntry(timestamp="2024-03-15T03:00:55Z", level="ERROR", service="payments-service",
             message="Slow query detected: billing.calculate_tax() — duration 62340ms (threshold 5000ms)"),
    LogEntry(timestamp="2024-03-15T03:01:10Z", level="ERROR", service="payments-service",
             message="Transaction rollback: PaymentProcessingException — connection pool exhausted"),

    # api-gateway — red herring (downstream effect)
    LogEntry(timestamp="2024-03-15T03:01:00Z", level="WARN",  service="api-gateway",
             message="Upstream timeout on /api/payments — 504 returned to client"),
    LogEntry(timestamp="2024-03-15T03:01:22Z", level="ERROR", service="api-gateway",
             message="Circuit breaker OPEN for payments-service after 10 consecutive failures"),

    # order-service — red herring (downstream, shares DB cluster)
    LogEntry(timestamp="2024-03-15T03:01:05Z", level="WARN",  service="order-service",
             message="DB query latency p99 = 8200ms — orders read_replica lagging behind primary"),
    LogEntry(timestamp="2024-03-15T03:01:30Z", level="WARN",  service="order-service",
             message="Slow queries: SELECT * FROM orders WHERE status='pending' — 4200ms"),

    # billing-module internal — key evidence
    LogEntry(timestamp="2024-03-15T03:00:40Z", level="WARN",  service="billing-module",
             message="Tax calculation running full table scan on tax_rules (18M rows) — missing index"),
    LogEntry(timestamp="2024-03-15T03:00:43Z", level="ERROR", service="billing-module",
             message="calculate_tax() holding DB connection for >60s — transaction not released"),
]

# ── Metrics data (agent unlocks via QUERY_METRICS) ───────────────────────────

ALL_METRICS: Dict[str, Any] = {
    "db.connection_pool.active": Metric(
        name="db.connection_pool.active",
        unit="connections",
        timestamps=["02:58Z", "02:59Z", "03:00Z", "03:01Z", "03:02Z"],
        values=[12.0, 45.0, 88.0, 100.0, 100.0],   # pool exhaustion visible here
    ),
    "payments.error_rate": Metric(
        name="payments.error_rate",
        unit="%",
        timestamps=["02:58Z", "02:59Z", "03:00Z", "03:01Z", "03:02Z"],
        values=[0.1, 0.2, 12.0, 54.0, 67.0],
    ),
    "api_gateway.latency_p99": Metric(
        name="api_gateway.latency_p99",
        unit="ms",
        timestamps=["02:58Z", "02:59Z", "03:00Z", "03:01Z", "03:02Z"],
        values=[120.0, 145.0, 890.0, 4200.0, 9800.0],
    ),
    "disk.usage.payments_db": Metric(
        name="disk.usage.payments_db",
        unit="%",
        timestamps=["02:58Z", "02:59Z", "03:00Z", "03:01Z", "03:02Z"],
        values=[84.0, 85.0, 85.0, 85.0, 85.0],     # flat — red herring
    ),
    "billing.query_duration_p99": Metric(
        name="billing.query_duration_p99",
        unit="ms",
        timestamps=["02:58Z", "02:59Z", "03:00Z", "03:01Z", "03:02Z"],
        values=[800.0, 1200.0, 18000.0, 62000.0, 65000.0],  # spike = smoking gun
    ),
}

GROUND_TRUTH = {
    "root_cause_service": "payments-service",
    "root_cause_keywords": [
        "connection pool", "hikari", "billing", "slow query",
        "calculate_tax", "exhausted", "jdbc",
    ],
    "key_evidence_metrics":  {"db.connection_pool.active", "billing.query_duration_p99"},
    "key_evidence_log_terms": {"hikari", "connection pool", "billing", "calculate_tax"},
}

MAX_STEPS = 20


# ── Grader ────────────────────────────────────────────────────────────────────

def grade_root_cause(state: IncidentState) -> IncidentReward:
    r = IncidentReward()

    submitted_service = state.info.get("submitted_root_cause_service", "").lower()
    submitted_reason  = state.info.get("submitted_root_cause_reason",  "").lower()

    # 1. Correct service identified?
    if "payments" in submitted_service:
        r.correct_service = 1.0
    elif submitted_service in ("billing-module", "billing"):
        r.correct_service = 0.7   # partially correct — billing is inside payments
    else:
        r.correct_service = 0.0

    # 2. Root cause explanation quality
    keyword_hits = sum(
        1 for kw in GROUND_TRUTH["root_cause_keywords"]
        if kw in submitted_reason
    )
    r.correct_cause = min(1.0, keyword_hits / 4)   # 4+ keywords = full score

    # 3. Did the agent query relevant evidence before submitting?
    queried_metrics = set(state.queried_metrics)
    queried_logs    = set(" ".join(state.queried_log_terms).lower().split())

    metric_hits = queried_metrics & GROUND_TRUTH["key_evidence_metrics"]
    log_hits    = queried_logs    & GROUND_TRUTH["key_evidence_log_terms"]

    r.evidence_used = min(1.0, (len(metric_hits) * 0.3 + len(log_hits) * 0.2))

    # Weighted total
    r.total = round(
        0.40 * r.correct_service
        + 0.35 * r.correct_cause
        + 0.25 * r.evidence_used,
        4,
    )
    r.total = max(0.0, min(1.0, r.total))
    return r
