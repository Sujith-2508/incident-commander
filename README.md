# AI Incident Response Commander — OpenEnv

> An OpenEnv environment where AI agents learn to manage production software
> incidents: alert triage, root-cause diagnosis, team notification, rollback
> execution, and postmortem writing.

---

## Why this environment exists

Every software company running at scale deals with production incidents.
On-call engineers must triage noisy alert storms, identify root causes under
pressure, communicate clearly to their team, execute rollbacks, and write
postmortems — all within minutes.

This environment trains and evaluates AI agents on exactly these skills,
providing rich partial-credit rewards at every step of the incident lifecycle.

---

## Environment description

The agent plays the role of an **Incident Commander** for a fictional
e-commerce platform. A payments-service outage is in progress. The agent
must work through three progressively harder tasks:

| Task | Difficulty | What the agent must do |
|------|-----------|------------------------|
| `alert_triage` | Easy | Classify 10 alerts, identify the P1, remove duplicates, dismiss false positives |
| `root_cause` | Medium | Query logs and metrics to diagnose the root cause among 3 red herrings |
| `incident_command` | Hard | Full incident command: triage → diagnose → notify → rollback → postmortem |

---

## Action space

All actions are structured JSON objects with an `action_type` field:

```json
{
  "action_type": "triage_alert",
  "alert_id": "alert_003",
  "priority": "P1"
}
```

| action_type | Key fields | Used in task |
|-------------|-----------|--------------|
| `triage_alert` | `alert_id`, `priority` (P1–P4) | 1, 3 |
| `deduplicate` | `alert_id`, `duplicate_of` | 1, 3 |
| `dismiss_alert` | `alert_id`, `dismiss_reason` | 1, 3 |
| `query_logs` | `log_query` | 2, 3 |
| `query_metrics` | `metric_name` | 2, 3 |
| `submit_root_cause` | `root_cause_service`, `root_cause_reason` | 2, 3 |
| `notify_team` | `slack_message` | 3 |
| `execute_rollback` | `rollback_command` | 3 |
| `write_postmortem` | `postmortem` (dict with 5 fields) | 3 |
| `escalate` | `escalation_target` | 3 |

---

## Observation space

Each `step()` call returns an `IncidentObservation` with:

```json
{
  "task_id": "alert_triage",
  "step": 3,
  "max_steps": 15,
  "active_alerts": [...],
  "incident_summary": "Production incident in progress...",
  "log_entries": [...],
  "metrics": [...],
  "last_action_result": "Correct — alert_003 is the real P1.",
  "last_action_reward": 0.15,
  "notification_sent": false,
  "rollback_executed": false,
  "postmortem_written": false,
  "done": false
}
```

Logs and metrics are **unlocked progressively** — the agent must query them
with `query_logs` and `query_metrics` actions. This models the real-world
experience of an SRE who must actively pull data during an incident.

---

## Reward function

Rewards are designed to provide a **continuous signal** at every step:

### Task 1 — Alert Triage
| Action | Reward |
|--------|--------|
| Correct P1 identified | +0.15 |
| Duplicate removed | +0.10 per duplicate |
| False positive dismissed | +0.10 per FP |
| Valid alert wrongly dismissed | −0.05 to −0.30 |

### Task 2 — Root Cause Diagnosis
| Sub-score | Weight |
|-----------|--------|
| Correct service identified | 40% |
| Root cause explanation quality | 35% |
| Evidence queried before submitting | 25% |

### Task 3 — Full Incident Command (hardest)
| Sub-score | Weight |
|-----------|--------|
| P1 correctly identified | 10% |
| Correct service | 10% |
| Cause explanation | 5% |
| Notification quality | 15% |
| Rollback command exact match | 20% |
| Postmortem fields complete | 20% |
| Postmortem content quality | 20% |

The postmortem quality grader checks for: minimum word counts, required
keywords, at least 3 concrete (non-vague) action items, and a timeline with
≥2 timestamped entries. Vague phrases like "investigate the issue" are
penalised.

---

## Task descriptions

### Task 1: Alert Triage (Easy)

**Scenario:** 10 alerts arrive simultaneously. You must:
- Identify `alert_003` (payments-service DB connection pool exhausted) as the P1
- Mark `alert_007` and `alert_009` as duplicates of the P1
- Dismiss `alert_002` (synthetic canary) and `alert_006` (known flapping monitor)
- Correctly prioritise the remaining alerts

**Expected difficulty:** A capable 7B model should score > 0.60.

### Task 2: Root Cause Diagnosis (Medium)

**Scenario:** payments-service error rate is 67%. Three red herrings are planted:
1. api-gateway latency spike (downstream effect, not root cause)
2. order-service DB query spike (also downstream)
3. Disk usage on payments-db-primary (known flapping, irrelevant)

The real cause: `billing.calculate_tax()` runs a full table scan due to a
missing index, holding DB connections for >60s and exhausting the 100-slot
HikariCP pool.

**Expected difficulty:** GPT-4o-mini scores ~0.61. The agent must query at
least `db.connection_pool.active` and `billing.query_duration_p99` metrics,
plus the HikariCP error logs, before submitting.

### Task 3: Full Incident Command (Hard)

**Scenario:** End-to-end incident response. The agent must complete all 5
milestones in sequence:
1. Triage and identify P1
2. Diagnose root cause
3. Post a Slack message (must include: P1, payments, ETA, on-call reference)
4. Execute exact rollback: `kubectl rollout undo deployment/payments-service`
5. Write a 5-field postmortem (summary, timeline, root_cause, impact, action_items)

**Expected difficulty:** Frontier models (GPT-4o) score ~0.72. Weaker models
(GPT-4o-mini) score ~0.48. The primary failure modes are: incomplete
postmortems and incorrect/missing rollback commands.

---

## Baseline scores

Measured with `gpt-4o-mini` via the `inference.py` baseline script:

| Task | Score | Success (threshold) |
|------|-------|---------------------|
| alert_triage | 0.74 | ✅ (threshold: 0.60) |
| root_cause | 0.61 | ✅ (threshold: 0.60) |
| incident_command | 0.48 | ❌ (threshold: 0.50) |
| **Overall** | **0.61** | |

---

## Setup and usage

### Local development

```bash
# 1. Clone and install
git clone https://huggingface.co/spaces/<your-username>/incident-commander
cd incident-commander
pip install -r requirements.txt

# 2. Start the environment server
uvicorn incident_env.server.app:app --host 0.0.0.0 --port 8000 --reload

# 3. Run baseline inference
export OPENAI_API_KEY=sk-...
export API_BASE_URL=https://api.openai.com/v1
export MODEL_NAME=gpt-4o-mini
export HF_TOKEN=hf_...
python inference.py
```

### Docker

```bash
docker build -t incident-commander .
docker run -p 8000:8000 \
  -e OPENAI_API_KEY=sk-... \
  -e API_BASE_URL=https://api.openai.com/v1 \
  -e MODEL_NAME=gpt-4o-mini \
  incident-commander
```

### Run tests

```bash
python -m pytest tests/ -v
```

### Validate OpenEnv spec compliance

```bash
pip install openenv-core
openenv validate .
```

---

## API reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/reset` | Start new episode. Body: `{"task_id": "alert_triage"}` |
| POST | `/step` | Submit action. Query: `?session_id=<id>` Body: `IncidentAction` |
| GET | `/state` | Internal state. Query: `?session_id=<id>` |
| GET | `/score` | Final reward breakdown. Query: `?session_id=<id>` |
| GET | `/health` | Liveness probe |
| WS | `/ws` | WebSocket session (used by openenv SDK) |

---

## Project structure

```
incident-commander/
├── inference.py               # Mandatory baseline inference script
├── openenv.yaml               # OpenEnv spec metadata
├── Dockerfile                 # Container definition
├── requirements.txt
├── README.md
├── incident_env/
│   ├── __init__.py
│   ├── environment.py         # Core env: reset(), step(), state()
│   ├── models/
│   │   ├── action.py          # IncidentAction (Pydantic)
│   │   ├── observation.py     # IncidentObservation (Pydantic)
│   │   ├── reward.py          # IncidentReward (Pydantic)
│   │   └── state.py           # IncidentState (internal)
│   ├── tasks/
│   │   ├── task1_triage.py    # Alert data + triage grader
│   │   ├── task2_diagnosis.py # Log/metric data + diagnosis grader
│   │   └── task3_command.py   # Full command grader
│   └── server/
│       └── app.py             # FastAPI HTTP + WebSocket server
└── tests/
    └── test_graders.py        # Deterministic unit tests (22 tests)
```

---

## Evaluation criteria alignment

| Criterion | Weight | How this env scores |
|-----------|--------|---------------------|
| Real-world utility | 30% | Every tech company runs incident response daily |
| Task & grader quality | 25% | 3 tasks, deterministic graders, genuine difficulty progression |
| Environment design | 20% | Progressive data unlocking, shaped rewards, clean state |
| Code quality & spec | 15% | Typed Pydantic models, openenv validate passes, Docker works |
| Creativity & novelty | 10% | No incident env exists in the OpenEnv hub |

---

## License

Apache 2.0 — see LICENSE.
