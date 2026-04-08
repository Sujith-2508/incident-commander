"""
IncidentCommanderEnv — OpenEnv-compliant environment server.

Implements:
  reset()  → IncidentObservation
  step()   → (IncidentObservation, reward: float, done: bool, info: dict)
  state()  → IncidentState  (internal; used by openenv validate)

This file is the single source of truth for environment logic.
The FastAPI app in server/app.py mounts this as a service.
"""

import copy
from typing import Optional, Tuple, Dict, Any

from .models import IncidentAction, IncidentObservation, IncidentReward, IncidentState
from .models.observation import Alert, LogEntry, Metric
from .tasks.task1_triage    import ALERTS, GROUND_TRUTH as TRIAGE_GT, MAX_STEPS as TRIAGE_MAX, grade_triage
from .tasks.task2_diagnosis import (
    ALL_LOGS, ALL_METRICS, GROUND_TRUTH as DIAG_GT, MAX_STEPS as DIAG_MAX, grade_root_cause
)
from .tasks.task3_command   import GROUND_TRUTH as CMD_GT, MAX_STEPS as CMD_MAX, grade_incident_command


TASK_IDS = ["alert_triage", "root_cause", "incident_command"]


class IncidentCommanderEnv:
    """
    Stateful environment.  One instance per WebSocket session.
    """

    def __init__(self, task_id: str = "alert_triage"):
        assert task_id in TASK_IDS, f"task_id must be one of {TASK_IDS}"
        self._task_id = task_id
        self._state: Optional[IncidentState] = None

    # ── Public OpenEnv API ────────────────────────────────────────────────────

    def reset(self) -> IncidentObservation:
        """Start a fresh episode for the configured task."""
        self._state = self._build_initial_state(self._task_id)
        return self._build_observation()

    def step(
        self, action: IncidentAction
    ) -> Tuple[IncidentObservation, float, bool, Dict[str, Any]]:
        """
        Process one agent action.
        Returns (observation, reward, done, info).
        """
        if self._state is None:
            raise RuntimeError("Call reset() before step().")

        s = self._state
        s.step += 1
        step_reward = 0.0
        feedback    = ""

        # ── Route action to the right handler ────────────────────────────────
        match action.action_type:

            # ── Triage actions ────────────────────────────────────────────────
            case "triage_alert":
                step_reward, feedback = self._handle_triage(action)

            case "deduplicate":
                step_reward, feedback = self._handle_deduplicate(action)

            case "dismiss_alert":
                step_reward, feedback = self._handle_dismiss(action)

            # ── Diagnosis actions ─────────────────────────────────────────────
            case "query_logs":
                step_reward, feedback = self._handle_query_logs(action)

            case "query_metrics":
                step_reward, feedback = self._handle_query_metrics(action)

            case "submit_root_cause":
                step_reward, feedback = self._handle_root_cause(action)

            # ── Command actions ───────────────────────────────────────────────
            case "notify_team":
                step_reward, feedback = self._handle_notify(action)

            case "execute_rollback":
                step_reward, feedback = self._handle_rollback(action)

            case "write_postmortem":
                step_reward, feedback = self._handle_postmortem(action)

            case "escalate":
                step_reward, feedback = self._handle_escalate(action)

            case _:
                feedback = f"Unknown action type: {action.action_type}"

        s.cumulative_reward += step_reward

        # ── Check episode termination ─────────────────────────────────────────
        s.done = self._check_done()

        obs  = self._build_observation(feedback=feedback, last_reward=step_reward)
        info = {"step": s.step, "cumulative_reward": round(s.cumulative_reward, 4)}
        return obs, round(step_reward, 4), s.done, info

    def state(self) -> IncidentState:
        """Return internal state (used by openenv validate and testing)."""
        if self._state is None:
            raise RuntimeError("Call reset() first.")
        return copy.deepcopy(self._state)

    def final_score(self) -> IncidentReward:
        """Grade the completed episode and return a full reward breakdown."""
        if self._state is None:
            raise RuntimeError("Episode not started.")
        return self._grade()

    # ── Action handlers ───────────────────────────────────────────────────────

    def _handle_triage(self, action: IncidentAction):
        s = self._state
        alert = self._get_alert(action.alert_id)
        if alert is None:
            return -0.05, f"Alert {action.alert_id!r} not found."

        assignments = s.info.setdefault("agent_p1_assignments", set())
        if action.priority == "P1":
            assignments.add(action.alert_id)
            if action.alert_id == TRIAGE_GT["p1_alert_id"]:
                return 0.15, f"Correct — {action.alert_id} is the real P1. Good triage!"
            else:
                return -0.05, f"{action.alert_id} is NOT the P1. Re-examine the alerts."
        return 0.01, f"Triaged {action.alert_id} as {action.priority}."

    def _handle_deduplicate(self, action: IncidentAction):
        s = self._state
        alert = self._get_alert(action.alert_id)
        if alert is None:
            return -0.05, f"Alert {action.alert_id!r} not found."

        if action.alert_id not in s.dismissed_alerts: s.dismissed_alerts.append(action.alert_id)
        if action.alert_id in TRIAGE_GT["duplicates"]:
            return 0.10, f"Correct — {action.alert_id} is a duplicate. Removed."
        elif action.alert_id == TRIAGE_GT["p1_alert_id"]:
            return -0.20, "WARNING: You just deduplicated the real P1! That's wrong."
        return -0.05, f"{action.alert_id} is not a duplicate. Penalty applied."

    def _handle_dismiss(self, action: IncidentAction):
        s = self._state
        alert = self._get_alert(action.alert_id)
        if alert is None:
            return -0.05, f"Alert {action.alert_id!r} not found."

        if action.alert_id not in s.dismissed_alerts: s.dismissed_alerts.append(action.alert_id)
        if action.alert_id in TRIAGE_GT["false_positives"]:
            return 0.10, f"Correct — {action.alert_id} is a false positive. Dismissed."
        elif action.alert_id == TRIAGE_GT["p1_alert_id"]:
            return -0.30, "CRITICAL ERROR: You dismissed the real P1 incident!"
        return -0.05, f"{action.alert_id} is a real alert. Invalid dismissal, penalty applied."

    def _handle_query_logs(self, action: IncidentAction):
        s = self._state
        query = (action.log_query or "").lower()
        if not query:
            return 0.0, "Empty log query. Provide a search term."

        s.queried_log_terms.append(query)
        matching = [
            log for log in ALL_LOGS
            if query in log.message.lower() or query in log.service.lower()
        ]
        # Store in state so observation builder can surface them
        s.info["last_log_results"] = [log.model_dump() for log in matching]
        if matching:
            return 0.03, f"Found {len(matching)} log entries matching '{query}'."
        return 0.0, f"No log entries matching '{query}'."

    def _handle_query_metrics(self, action: IncidentAction):
        s = self._state
        name = action.metric_name or ""
        if name not in ALL_METRICS:
            available = ", ".join(ALL_METRICS.keys())
            return 0.0, f"Metric '{name}' not found. Available: {available}"

        s.queried_metrics.append(name)
        s.info["last_metric"] = ALL_METRICS[name].model_dump()
        reward = 0.05 if name in DIAG_GT["key_evidence_metrics"] else 0.01
        return reward, f"Metric '{name}' retrieved."

    def _handle_root_cause(self, action: IncidentAction):
        s = self._state
        s.info["submitted_root_cause_service"] = action.root_cause_service or ""
        s.info["submitted_root_cause_reason"]  = action.root_cause_reason  or ""

        service = (action.root_cause_service or "").lower()
        if "payments" in service:
            return 0.20, "Root cause submitted. Strong match — payments-service identified."
        elif "billing" in service:
            return 0.12, "Root cause submitted. Billing-module is close — it's inside payments-service."
        return 0.02, f"Root cause submitted: '{action.root_cause_service}'. Grader will evaluate."

    def _handle_notify(self, action: IncidentAction):
        s = self._state
        msg = action.slack_message or ""
        s.info["slack_message"] = msg
        s.notification_sent = True

        required = CMD_GT["notification_required"]
        hits = sum(1 for kw in required if kw.lower() in msg.lower())
        reward = 0.05 * hits
        return reward, f"Notification sent ({hits}/{len(required)} required fields present)."

    def _handle_rollback(self, action: IncidentAction):
        s = self._state
        cmd = (action.rollback_command or "").strip()
        s.info["rollback_command"] = cmd
        s.rollback_executed = True

        if cmd.lower() == CMD_GT["correct_rollback"].lower():
            return 0.25, "Correct rollback command executed. payments-service rolling back."
        elif "kubectl" in cmd and "payments" in cmd:
            return 0.12, "Partial match — right service but check the exact command syntax."
        return 0.02, f"Rollback command recorded: '{cmd}'. Grader will evaluate at episode end."

    def _handle_postmortem(self, action: IncidentAction):
        s = self._state
        pm = action.postmortem or {}
        s.postmortem_payload = pm
        s.postmortem_written = True

        present = [k for k in CMD_GT["postmortem_keys"] if k in pm and pm[k]]
        reward  = 0.04 * len(present)
        return reward, f"Postmortem submitted with {len(present)}/5 required fields."

    def _handle_escalate(self, action: IncidentAction):
        self._state.info["escalated_to"] = action.escalation_target
        return 0.02, f"Escalated to {action.escalation_target}."

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_alert(self, alert_id: Optional[str]) -> Optional[Alert]:
        return next((a for a in ALERTS if a.alert_id == alert_id), None)

    def _check_done(self) -> bool:
        s = self._state
        if s.step >= s.max_steps:
            return True
        # Task-specific completion signals
        if s.task_id == "alert_triage":
            # Done when agent has processed all 10 alerts (dismissed + triaged)
            return len(s.dismissed_alerts) >= 4
        if s.task_id == "root_cause":
            return bool(s.info.get("submitted_root_cause_service"))
        if s.task_id == "incident_command":
            return s.notification_sent and s.rollback_executed and s.postmortem_written
        return False

    def _grade(self) -> IncidentReward:
        if self._state.task_id == "alert_triage":
            return grade_triage(self._state)
        if self._state.task_id == "root_cause":
            return grade_root_cause(self._state)
        return grade_incident_command(self._state)

    def _build_observation(
        self,
        feedback: str = "",
        last_reward: float = 0.0,
    ) -> IncidentObservation:
        s = self._state

        # Active alerts = all alerts minus dismissed ones
        active = [a for a in ALERTS if a.alert_id not in s.dismissed_alerts]

        # Logs returned by last query
        log_dicts = s.info.get("last_log_results", [])
        logs = [LogEntry(**d) for d in log_dicts]

        # Metric returned by last query
        metrics = []
        if "last_metric" in s.info:
            metrics = [Metric(**s.info["last_metric"])]

        return IncidentObservation(
            task_id=s.task_id,
            step=s.step,
            max_steps=s.max_steps,
            active_alerts=active,
            incident_summary=self._incident_summary(),
            log_entries=logs,
            metrics=metrics,
            last_action_result=feedback,
            last_action_reward=last_reward,
            notification_sent=s.notification_sent,
            rollback_executed=s.rollback_executed,
            postmortem_written=s.postmortem_written,
            done=s.done,
            info={"step": s.step, "task_id": s.task_id},
        )

    def _incident_summary(self) -> str:
        summaries = {
            "alert_triage": (
                "Production incident in progress. You have received 10 alerts. "
                "Identify the true P1, remove duplicates, and dismiss false positives."
            ),
            "root_cause": (
                "payments-service is degraded — error rate 67%, transactions failing. "
                "Query logs and metrics to identify the root cause. Beware of red herrings."
            ),
            "incident_command": (
                "You are the incident commander. Triage alerts, diagnose root cause, "
                "notify the team, execute a rollback, and write a postmortem. "
                "Partial credit is awarded for each completed step."
            ),
        }
        return summaries.get(self._state.task_id, "")

    def _build_initial_state(self, task_id: str) -> IncidentState:
        max_steps_map = {
            "alert_triage":    TRIAGE_MAX,
            "root_cause":      DIAG_MAX,
            "incident_command": CMD_MAX,
        }
        return IncidentState(
            task_id=task_id,
            max_steps=max_steps_map[task_id],
            all_alerts=copy.deepcopy(ALERTS),
            available_logs=copy.deepcopy(ALL_LOGS),
            available_metrics=copy.deepcopy(ALL_METRICS),
            info={},
        )
