"""
main.py — FastAPI Backend

Thin API layer over run_batch.py so the dashboard (or anything else) can:
  - trigger a fresh batch run
  - fetch the latest summary metrics
  - fetch the full audit trail (optionally filtered by transaction_id)

Run with:  uvicorn main:app --reload --port 8000
Then visit http://localhost:8000/docs for interactive API docs.
"""

import json
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import run_batch

app = FastAPI(title="RecoverMate API", version="1.0")

# Allow the Streamlit dashboard (or any local frontend) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"status": "ok", "service": "RecoverMate API"}


@app.post("/run-batch")
def trigger_batch_run():
    """Runs the full recovery pipeline over the dataset and refreshes the logs."""
    try:
        run_batch.main()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"status": "completed"}


@app.get("/summary")
def get_summary():
    if not os.path.exists(run_batch.SUMMARY_OUT_PATH):
        raise HTTPException(status_code=404, detail="No batch summary yet. Call /run-batch first.")
    with open(run_batch.SUMMARY_OUT_PATH) as f:
        return json.load(f)


@app.get("/audit")
def get_audit(transaction_id: str | None = None):
    if not os.path.exists(run_batch.AUDIT_OUT_PATH):
        raise HTTPException(status_code=404, detail="No audit trail yet. Call /run-batch first.")
    with open(run_batch.AUDIT_OUT_PATH) as f:
        trails = json.load(f)
    if transaction_id:
        match = next((t for t in trails if t["transaction_id"] == transaction_id), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"No audit trail for {transaction_id}")
        return match
    return trails


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
