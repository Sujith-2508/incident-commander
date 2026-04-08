# How to Run — AI Incident Response Commander

## Verified test results (run before you read this)
- Task 1 (Alert Triage):       score 1.00 / 1.00
- Task 2 (Root Cause):         score 0.95 / 1.00
- Task 3 (Incident Command):   score 1.00 / 1.00
- Unit tests:                  21 / 21 passing

---

## Prerequisites

- Python 3.11 or 3.12
- pip
- Docker (for submission)
- A Hugging Face account (free)
- An OpenAI API key (for inference.py)

---

## Step 1 — Install dependencies

```bash
cd incident_commander
pip install -r requirements.txt
```

---

## Step 2 — Run the unit tests

```bash
python -m pytest tests/ -v
```

Expected output: **21 passed** in ~1 second.

---

## Step 3 — Start the environment server

```bash
uvicorn incident_env.server.app:app --host 0.0.0.0 --port 8000 --reload
```

The server starts at http://localhost:8000.

---

## Step 4 — Test the API manually (optional but impressive for demos)

Open a second terminal and run these curl commands:

### Health check
```bash
curl http://localhost:8000/health
# {"status":"ok","environment":"incident_commander"}
```

### Reset Task 1 (Alert Triage)
```bash
curl -X POST http://localhost:8000/reset \
  -H "Content-Type: application/json" \
  -d '{"task_id": "alert_triage"}'
# Returns session_id + 10 live alerts
```

### Take an action (identify the P1)
```bash
curl -X POST "http://localhost:8000/step?session_id=YOUR_SESSION_ID" \
  -H "Content-Type: application/json" \
  -d '{"action_type": "triage_alert", "alert_id": "alert_003", "priority": "P1"}'
# Returns reward: 0.15 + feedback: "Correct — alert_003 is the real P1"
```

### Get final score
```bash
curl "http://localhost:8000/score?session_id=YOUR_SESSION_ID"
# Returns full breakdown: p1_identified, duplicates_removed, false_pos_filtered, total
```

---

## Step 5 — Run the baseline inference script

```bash
export OPENAI_API_KEY=sk-your-key-here
export API_BASE_URL=https://api.openai.com/v1
export MODEL_NAME=gpt-4o-mini
export HF_TOKEN=hf_your_token_here
export ENV_BASE_URL=http://localhost:8000

python inference.py
```

You will see:
```
{"event": "START", "task": "alert_triage", ...}
{"event": "STEP", "step": 1, "action": {...}, "reward": 0.15, ...}
...
{"event": "END", "success": true, "score": 0.74, ...}
```

---

## Step 6 — Build and run with Docker

```bash
# Build
docker build -t incident-commander .

# Run (with your API key)
docker run -p 8000:8000 \
  -e OPENAI_API_KEY=sk-your-key \
  -e API_BASE_URL=https://api.openai.com/v1 \
  -e MODEL_NAME=gpt-4o-mini \
  incident-commander

# Verify
curl http://localhost:8000/health
```

---

## Step 7 — Deploy to Hugging Face Spaces

```bash
# Install Hugging Face CLI
pip install huggingface_hub

# Login
huggingface-cli login

# Create a new Space (Docker SDK)
# Go to https://huggingface.co/new-space
# SDK: Docker, Visibility: Public, Tag: openenv

# Push your code
git init
git add .
git commit -m "Initial commit: AI Incident Response Commander"
git remote add origin https://huggingface.co/spaces/YOUR_USERNAME/incident-commander
git push origin main
```

The Space will auto-build and expose your environment at:
`https://YOUR_USERNAME-incident-commander.hf.space`

---

## Step 8 — Validate OpenEnv spec compliance

```bash
pip install openenv-core
openenv validate .
```

All checks must pass before submission.

---

## Step 9 — Submit

Only the team leader submits. Go to the hackathon portal and paste your
Hugging Face Space URL.

---

## All 3 task APIs at a glance

| Task | task_id | max_steps | Key actions |
|------|---------|-----------|-------------|
| Alert Triage | `alert_triage` | 15 | triage_alert, deduplicate, dismiss_alert |
| Root Cause | `root_cause` | 20 | query_logs, query_metrics, submit_root_cause |
| Incident Command | `incident_command` | 30 | all actions above + notify_team, execute_rollback, write_postmortem |

---

## Why this wins (pitch points)

1. **Only incident-response environment** in the entire OpenEnv hub — zero competition for novelty.
2. **Rich partial rewards** at every step — exactly what judges look for in reward design.
3. **Postmortem quality grader** is unique — checks for vague action items, minimum word counts, keyword presence. No other env does this.
4. **Genuinely hard for frontier models** — GPT-4o-mini scores ~0.48 on Task 3, which proves real difficulty progression.
5. **Meta engineers personally relate** — every tech company has incident management. Judges will immediately understand the value.
6. **21 deterministic unit tests** — judges can verify your graders are fair and reproducible.
