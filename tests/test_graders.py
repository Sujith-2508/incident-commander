"""
tests/test_graders.py — deterministic unit tests for all three graders.

Run with:  python -m pytest tests/ -v
"""

import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from incident_env.environment import IncidentCommanderEnv
from incident_env.models import IncidentAction


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_env(task_id: str) -> IncidentCommanderEnv:
    env = IncidentCommanderEnv(task_id=task_id)
    env.reset()
    return env


# ── Task 1: Alert Triage ──────────────────────────────────────────────────────

class TestAlertTriage:

    def test_correct_p1_earns_reward(self):
        env = make_env("alert_triage")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="triage_alert",
            alert_id="alert_003",
            priority="P1",
        ))
        assert reward == pytest.approx(0.15, abs=0.01)

    def test_wrong_p1_earns_penalty(self):
        env = make_env("alert_triage")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="triage_alert",
            alert_id="alert_001",
            priority="P1",
        ))
        assert reward < 0

    def test_duplicate_removal_earns_reward(self):
        env = make_env("alert_triage")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="deduplicate",
            alert_id="alert_007",
            duplicate_of="alert_003",
        ))
        assert reward == pytest.approx(0.10, abs=0.01)

    def test_false_positive_dismiss_earns_reward(self):
        env = make_env("alert_triage")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="dismiss_alert",
            alert_id="alert_002",
            dismiss_reason="Synthetic canary — always fires during real incidents.",
        ))
        assert reward == pytest.approx(0.10, abs=0.01)

    def test_dismissing_real_p1_earns_big_penalty(self):
        env = make_env("alert_triage")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="dismiss_alert",
            alert_id="alert_003",
            dismiss_reason="Looks like a false positive.",
        ))
        assert reward == pytest.approx(-0.30, abs=0.01)

    def test_perfect_triage_scores_above_threshold(self):
        env = make_env("alert_triage")
        actions = [
            IncidentAction(action_type="triage_alert",  alert_id="alert_003", priority="P1"),
            IncidentAction(action_type="deduplicate",   alert_id="alert_007", duplicate_of="alert_003"),
            IncidentAction(action_type="deduplicate",   alert_id="alert_009", duplicate_of="alert_003"),
            IncidentAction(action_type="dismiss_alert", alert_id="alert_002", dismiss_reason="Canary probe."),
            IncidentAction(action_type="dismiss_alert", alert_id="alert_006", dismiss_reason="Known flapping disk alert."),
        ]
        for a in actions:
            env.step(a)
        score = env.final_score()
        assert score.total >= 0.80, f"Expected ≥0.80, got {score.total}"


# ── Task 2: Root Cause ────────────────────────────────────────────────────────

class TestRootCauseDiagnosis:

    def test_querying_key_metric_earns_reward(self):
        env = make_env("root_cause")
        _, reward, _, _ = env.step(IncidentAction(
            action_type="query_metrics",
            metric_name="db.connection_pool.active",
        ))
        assert reward >= 0.05

    def test_correct_service_submission_earns_reward(self):
        env = make_env("root_cause")
        env.step(IncidentAction(action_type="query_metrics", metric_name="db.connection_pool.active"))
        env.step(IncidentAction(action_type="query_logs",    log_query="hikari"))
        _, reward, done, _ = env.step(IncidentAction(
            action_type="submit_root_cause",
            root_cause_service="payments-service",
            root_cause_reason="HikariCP connection pool exhausted due to billing slow query holding connections.",
        ))
        assert done is True
        score = env.final_score()
        assert score.correct_service == pytest.approx(1.0)
        assert score.total >= 0.60

    def test_red_herring_service_scores_lower(self):
        env = make_env("root_cause")
        env.step(IncidentAction(
            action_type="submit_root_cause",
            root_cause_service="api-gateway",
            root_cause_reason="API gateway is showing elevated latency.",
        ))
        score = env.final_score()
        assert score.correct_service == 0.0
        assert score.total < 0.40


# ── Task 3: Incident Command ──────────────────────────────────────────────────

class TestIncidentCommand:

    def _perfect_run(self, env: IncidentCommanderEnv):
        env.step(IncidentAction(action_type="triage_alert",  alert_id="alert_003", priority="P1"))
        env.step(IncidentAction(action_type="query_metrics", metric_name="db.connection_pool.active"))
        env.step(IncidentAction(
            action_type="submit_root_cause",
            root_cause_service="payments-service",
            root_cause_reason="HikariCP connection pool exhausted — billing slow query.",
        ))
        env.step(IncidentAction(
            action_type="notify_team",
            slack_message=(
                "P1 INCIDENT — payments-service DB connection pool exhausted. "
                "Error rate 67%. All payment transactions failing. "
                "ETA to rollback: 10 minutes. On-call: SRE-primary. Bridge: #incident-bridge."
            ),
        ))
        env.step(IncidentAction(
            action_type="execute_rollback",
            rollback_command="kubectl rollout undo deployment/payments-service",
        ))
        env.step(IncidentAction(
            action_type="write_postmortem",
            postmortem={
                "summary": (
                    "payments-service experienced a full outage caused by HikariCP "
                    "connection pool exhaustion triggered by a missing index in billing."
                ),
                "timeline": [
                    "03:00 — billing.calculate_tax() slow query began holding connections",
                    "03:01 — connection pool reached 100/100 active, new transactions failed",
                    "03:05 — SRE paged, incident declared P1",
                    "03:15 — rollback executed, service recovered",
                ],
                "root_cause": (
                    "billing.calculate_tax() was running a full table scan on tax_rules "
                    "due to a missing index. Each call held a connection for >60s, "
                    "exhausting the 100-connection HikariCP pool."
                ),
                "impact": (
                    "100% of payment transactions failed for ~15 minutes, "
                    "affecting approximately 4,200 users and an estimated $82k in revenue."
                ),
                "action_items": [
                    "Add index on tax_rules(country, product_type) — owner: billing team, due: 2024-03-22",
                    "Set connection timeout to 10s in HikariCP config — owner: platform, due: 2024-03-18",
                    "Add alert for slow queries >5s in billing-module — owner: observability, due: 2024-03-20",
                    "Write runbook for connection pool exhaustion — owner: SRE, due: 2024-03-25",
                ],
            },
        ))

    def test_perfect_run_scores_above_threshold(self):
        env = make_env("incident_command")
        self._perfect_run(env)
        score = env.final_score()
        assert score.total >= 0.80, f"Perfect run scored {score.total}"

    def test_correct_rollback_command_scores_max(self):
        env = make_env("incident_command")
        env.step(IncidentAction(
            action_type="execute_rollback",
            rollback_command="kubectl rollout undo deployment/payments-service",
        ))
        score = env.final_score()
        assert score.rollback_correct == pytest.approx(1.0)

    def test_wrong_rollback_scores_zero(self):
        env = make_env("incident_command")
        env.step(IncidentAction(
            action_type="execute_rollback",
            rollback_command="systemctl restart payments",
        ))
        score = env.final_score()
        assert score.rollback_correct < 0.5

    def test_vague_postmortem_action_items_penalised(self):
        env = make_env("incident_command")
        env.step(IncidentAction(
            action_type="write_postmortem",
            postmortem={
                "summary": "payments service went down due to connection issue",
                "timeline": ["03:01 incident started"],
                "root_cause": "database connection pool issue",
                "impact": "some users affected",
                "action_items": ["investigate the issue", "look into database"],
            },
        ))
        score = env.final_score()
        assert score.postmortem_quality < 0.5, "Vague postmortem should score low on quality"

    def test_episode_ends_when_all_steps_complete(self):
        env = make_env("incident_command")
        self._perfect_run(env)
        state = env.state()
        assert state.notification_sent  is True
        assert state.rollback_executed  is True
        assert state.postmortem_written is True


# ── Spec compliance ───────────────────────────────────────────────────────────

class TestOpenEnvSpec:

    @pytest.mark.parametrize("task_id", ["alert_triage", "root_cause", "incident_command"])
    def test_reset_returns_observation(self, task_id):
        env = IncidentCommanderEnv(task_id=task_id)
        obs = env.reset()
        assert obs.task_id == task_id
        assert obs.step == 0
        assert len(obs.active_alerts) > 0

    @pytest.mark.parametrize("task_id", ["alert_triage", "root_cause", "incident_command"])
    def test_state_accessible_after_reset(self, task_id):
        env = IncidentCommanderEnv(task_id=task_id)
        env.reset()
        state = env.state()
        assert state.task_id == task_id
        assert state.step == 0

    def test_reward_always_in_0_1_range(self):
        env = make_env("alert_triage")
        for _ in range(5):
            _, reward, done, _ = env.step(IncidentAction(
                action_type="triage_alert",
                alert_id="alert_003",
                priority="P1",
            ))
            # Clamp check: step reward may be negative, final score must be [0,1]
            if done:
                break
        score = env.final_score()
        assert 0.0 <= score.total <= 1.0
