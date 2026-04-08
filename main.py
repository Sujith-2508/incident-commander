"""
main.py — entrypoint for running the environment server directly.

Usage:
  python main.py
  # or
  uvicorn main:app --host 0.0.0.0 --port 8000
"""

import uvicorn
from incident_env.server.app import app

if __name__ == "__main__":
    uvicorn.run(
        "incident_env.server.app:app",
        host="0.0.0.0",
        port=8000,
        workers=2,
        log_level="info",
    )
