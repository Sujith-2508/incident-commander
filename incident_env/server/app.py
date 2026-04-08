"""
FastAPI server exposing the OpenEnv-compliant HTTP + WebSocket endpoints.

Endpoints
---------
POST  /reset          body: {"task_id": "alert_triage"}
POST  /step           body: IncidentAction JSON
GET   /state          returns IncidentState JSON
GET   /score          returns IncidentReward JSON (final grade)
GET   /health         liveness probe
WS    /ws             WebSocket session (openenv SDK uses this)
"""

import json
import uuid
from contextlib import asynccontextmanager
from typing import Dict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ..environment import IncidentCommanderEnv
from ..models import IncidentAction

# ── Session store (in-memory; one env per WebSocket session) ──────────────────

_sessions: Dict[str, IncidentCommanderEnv] = {}


# ── App factory ───────────────────────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Incident Response Commander — OpenEnv",
        version="1.0.0",
        description=(
            "An OpenEnv environment where AI agents learn to manage "
            "production software incidents: triage, diagnose, command."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── HTTP endpoints ────────────────────────────────────────────────────────

    class ResetRequest(BaseModel):
        task_id: str = "alert_triage"
        session_id: str = ""

    @app.get("/health")
    async def health():
        return {"status": "ok", "environment": "incident_commander"}

    @app.post("/reset")
    async def reset(req: ResetRequest = Body(default=None)):
        if req is None:
            req = ResetRequest()
        session_id = req.session_id or str(uuid.uuid4())
        env = IncidentCommanderEnv(task_id=req.task_id)
        _sessions[session_id] = env
        obs = env.reset()
        return {"session_id": session_id, "observation": obs.dict()}

    @app.post("/step")
    async def step(action: IncidentAction, session_id: str = Query(...)):
        env = _get_session(session_id)
        obs, reward, done, info = env.step(action)
        return {
            "observation": obs.dict(),
            "reward": reward,
            "done": done,
            "info": info,
        }

    @app.get("/state")
    async def get_state(session_id: str = Query(...)):
        env = _get_session(session_id)
        return env.state().dict()

    @app.get("/score")
    async def get_score(session_id: str = Query(...)):
        env = _get_session(session_id)
        return env.final_score().dict()

    # ── WebSocket endpoint (openenv SDK protocol) ─────────────────────────────

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        session_id = str(uuid.uuid4())
        env: IncidentCommanderEnv = None

        try:
            async for raw in ws.iter_text():
                msg = json.loads(raw)
                method = msg.get("method")

                if method == "reset":
                    task_id = msg.get("params", {}).get("task_id", "alert_triage")
                    env = IncidentCommanderEnv(task_id=task_id)
                    _sessions[session_id] = env
                    obs = env.reset()
                    await ws.send_text(json.dumps({
                        "id": msg.get("id"),
                        "result": {
                            "observation": obs.dict(),
                            "session_id": session_id,
                        },
                    }))

                elif method == "step":
                    if env is None:
                        await ws.send_text(json.dumps({"error": "Call reset first."}))
                        continue
                    action_data = msg.get("params", {})
                    action = IncidentAction(**action_data)
                    obs, reward, done, info = env.step(action)
                    await ws.send_text(json.dumps({
                        "id": msg.get("id"),
                        "result": {
                            "observation": obs.dict(),
                            "reward": reward,
                            "done": done,
                            "info": info,
                        },
                    }))

                elif method == "state":
                    if env is None:
                        await ws.send_text(json.dumps({"error": "Call reset first."}))
                        continue
                    await ws.send_text(json.dumps({
                        "id": msg.get("id"),
                        "result": env.state().dict(),
                    }))

                elif method == "score":
                    if env is None:
                        await ws.send_text(json.dumps({"error": "Call reset first."}))
                        continue
                    await ws.send_text(json.dumps({
                        "id": msg.get("id"),
                        "result": env.final_score().dict(),
                    }))

                else:
                    await ws.send_text(json.dumps({"error": f"Unknown method: {method}"}))

        except WebSocketDisconnect:
            _sessions.pop(session_id, None)
        except Exception as exc:
            await ws.send_text(json.dumps({"error": str(exc)}))
            _sessions.pop(session_id, None)

    return app


def _get_session(session_id: str) -> IncidentCommanderEnv:
    env = _sessions.get(session_id)
    if env is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found. Call /reset first.")
    return env


app = create_app()
