"""
inference.py — Baseline inference script for AI Incident Response Commander.

MANDATORY FORMAT: This script emits structured stdout logs in the exact
[START] / [STEP] / [END] format required by the hackathon evaluator.
Any deviation in field names or ordering causes incorrect scoring.

Usage
-----
  export OPENAI_API_KEY=sk-...
  export API_BASE_URL=https://api.openai.com/v1        # or your custom endpoint
  export MODEL_NAME=gpt-4o-mini                        # or any OpenAI-compatible model
  export HF_TOKEN=hf_...                               # your Hugging Face token
  python inference.py
"""

import asyncio
import json
import os
import sys
import time
import httpx
from openai import AsyncOpenAI

# ── Configuration ─────────────────────────────────────────────────────────────

API_BASE_URL  = os.environ.get("API_BASE_URL",  "https://api.openai.com/v1")
MODEL_NAME    = os.environ.get("MODEL_NAME",    "gpt-4o-mini")
HF_TOKEN      = os.environ.get("HF_TOKEN",      "")

ENV_BASE_URL  = os.environ.get("ENV_BASE_URL",  "http://localhost:8000")

TASKS = [
    {"task_id": "alert_triage",      "max_steps": 15, "max_reward": 1.0, "threshold": 0.6},
    {"task_id": "root_cause",        "max_steps": 20, "max_reward": 1.0, "threshold": 0.6},
    {"task_id": "incident_command",  "max_steps": 30, "max_reward": 1.0, "threshold": 0.5},
]

SYSTEM_PROMPT = """You are an expert Site Reliability Engineer (SRE) acting as an AI incident commander.

You interact with an incident response environment using structured JSON actions.
Always respond with a single valid JSON object matching the IncidentAction schema.

Available action_types and their required fields:
- triage_alert:      { action_type, alert_id, priority }           priority = P1|P2|P3|P4
- deduplicate:       { action_type, alert_id, duplicate_of }
- dismiss_alert:     { action_type, alert_id, dismiss_reason }
- query_logs:        { action_type, log_query }
- query_metrics:     { action_type, metric_name }
- submit_root_cause: { action_type, root_cause_service, root_cause_reason }
- notify_team:       { action_type, slack_message }                 must include severity, service, ETA, on-call
- execute_rollback:  { action_type, rollback_command }
- write_postmortem:  { action_type, postmortem }                    postmortem = {summary, timeline, root_cause, impact, action_items}
- escalate:          { action_type, escalation_target }

Respond ONLY with a JSON object. No explanation, no markdown fences."""


# ── Structured logging (hackathon-required format) ────────────────────────────

def log_start(task: str, env: str, model: str):
    print(json.dumps({
        "event":      "START",
        "task":       task,
        "env":        env,
        "model":      model,
        "timestamp":  time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }), flush=True)


def log_step(step: int, action: dict, reward: float, done: bool, error=None):
    print(json.dumps({
        "event":   "STEP",
        "step":    step,
        "action":  action,
        "reward":  round(reward, 4),
        "done":    done,
        "error":   error,
    }), flush=True)


def log_end(success: bool, steps: int, score: float, rewards: list):
    print(json.dumps({
        "event":   "END",
        "success": success,
        "steps":   steps,
        "score":   round(score, 4),
        "rewards": [round(r, 4) for r in rewards],
    }), flush=True)


# ── OpenAI-compatible LLM call ────────────────────────────────────────────────

async def get_agent_action(
    client: AsyncOpenAI,
    observation: dict,
    history: list[str],
    task_id: str,
) -> dict:
    """Ask the LLM what action to take given the current observation."""

    obs_text = json.dumps(observation, indent=2, default=str)
    history_text = "\n".join(history[-6:])   # last 6 steps for context window

    user_content = f"""Current task: {task_id}

Recent history:
{history_text}

Current observation:
{obs_text}

What is your next action? Respond with a single JSON object."""

    response = await client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_content},
        ],
        temperature=0.2,
        max_tokens=800,
    )
    raw = response.choices[0].message.content.strip()

    # Strip markdown fences if model adds them
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    return json.loads(raw)


# ── Episode runner ────────────────────────────────────────────────────────────

async def run_episode(
    client:    AsyncOpenAI,
    http:      httpx.AsyncClient,
    task_cfg:  dict,
) -> float:
    task_id   = task_cfg["task_id"]
    max_steps = task_cfg["max_steps"]
    threshold = task_cfg["threshold"]

    BENCHMARK = "incident_commander_v1"
    log_start(task=task_id, env=BENCHMARK, model=MODEL_NAME)

    rewards    = []
    history    = []
    score      = 0.0
    success    = False
    steps_done = 0

    try:
        # ── Reset the environment ─────────────────────────────────────────────
        reset_resp = await http.post(
            f"{ENV_BASE_URL}/reset",
            json={"task_id": task_id},
        )
        reset_resp.raise_for_status()
        reset_data = reset_resp.json()
        session_id = reset_data["session_id"]
        observation = reset_data["observation"]

        # ── Agent loop ────────────────────────────────────────────────────────
        for step_num in range(1, max_steps + 1):
            if observation.get("done"):
                break

            # Get action from LLM
            try:
                action = await get_agent_action(client, observation, history, task_id)
            except Exception as e:
                log_step(step_num, {}, 0.0, False, error=str(e))
                history.append(f"Step {step_num}: LLM error — {e}")
                continue

            # Execute action in environment
            try:
                step_resp = await http.post(
                    f"{ENV_BASE_URL}/step",
                    params={"session_id": session_id},
                    json=action,
                )
                step_resp.raise_for_status()
                step_data = step_resp.json()
            except Exception as e:
                log_step(step_num, action, 0.0, False, error=str(e))
                history.append(f"Step {step_num}: env error — {e}")
                continue

            reward      = step_data.get("reward", 0.0)
            done        = step_data.get("done", False)
            observation = step_data.get("observation", {})
            feedback    = observation.get("last_action_result", "")

            rewards.append(reward)
            steps_done = step_num
            log_step(step_num, action, reward, done, error=None)
            history.append(
                f"Step {step_num}: {action.get('action_type')} → reward {reward:+.3f} | {feedback[:80]}"
            )

            if done:
                break

        # ── Final score ───────────────────────────────────────────────────────
        score_resp = await http.get(
            f"{ENV_BASE_URL}/score",
            params={"session_id": session_id},
        )
        if score_resp.status_code == 200:
            final = score_resp.json()
            score = final.get("total", 0.0)
        else:
            score = sum(rewards) / max(len(rewards), 1)

        score   = max(0.0, min(1.0, score))
        success = score >= threshold

    except Exception as e:
        print(f"[ERROR] Episode failed: {e}", file=sys.stderr, flush=True)
        score   = 0.0
        success = False

    log_end(success=success, steps=steps_done, score=score, rewards=rewards)
    return score


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    client = AsyncOpenAI(base_url=API_BASE_URL, api_key=os.environ["OPENAI_API_KEY"])

    async with httpx.AsyncClient(timeout=60.0) as http:
        # Health check
        try:
            hc = await http.get(f"{ENV_BASE_URL}/health")
            hc.raise_for_status()
            print(f"[INFO] Environment healthy: {hc.json()}", flush=True)
        except Exception as e:
            print(f"[ERROR] Cannot reach environment at {ENV_BASE_URL}: {e}", file=sys.stderr)
            sys.exit(1)

        # Run all 3 tasks
        all_scores = []
        for task_cfg in TASKS:
            print(f"\n{'='*60}", flush=True)
            print(f"[INFO] Starting task: {task_cfg['task_id']}", flush=True)
            score = await run_episode(client, http, task_cfg)
            all_scores.append(score)
            print(f"[INFO] Task score: {score:.4f}", flush=True)

        overall = sum(all_scores) / len(all_scores)
        print(f"\n{'='*60}", flush=True)
        print(f"[FINAL] Overall score across all tasks: {overall:.4f}", flush=True)
        print(f"[FINAL] Per-task scores: {[round(s,4) for s in all_scores]}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
