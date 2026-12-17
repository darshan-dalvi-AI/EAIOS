"""The two agents the setup wizard installs must not use up the Free plan's
custom-agent allowance.

Found while writing the IT-services walkthrough: after choosing "IT Services &
Consulting" (which adds SOW Analyst and Runbook Engineer), Agent Studio on
Free refused the customer's first own agent with "Free includes 2 custom
agents" - the guide's "build your own agent" step was impossible.
"""
from fastapi.testclient import TestClient

from _feature_helpers import signup
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization


def _agent(name):
    return {"name": name, "description": "", "system_prompt": "Answer only from our procedures.", "tools": ["rag"]}


def test_free_workspace_can_still_build_its_own_agents_after_industry_setup():
    with TestClient(app) as c:
        _, h, j = signup(c)
        db = SessionLocal()
        try:
            db.get(Organization, j["user"]["org_id"]).plan = "free"
            db.commit()
        finally:
            db.close()

        r = c.post("/api/orgs/self/industry", headers=h, json={"industry": "it_services", "with_samples": False})
        assert r.status_code == 200, r.text
        names = {a["name"] for a in c.get("/api/studio/agents", headers=h).json()}
        assert {"SOW Analyst", "Runbook Engineer"} <= names

        usage = {u["key"]: u["used"] for u in c.get("/api/orgs/self/billing", headers=h).json()["usage"]}
        assert usage["custom_agents"] == 0

        assert c.post("/api/studio/agents", headers=h, json=_agent("Incident Commander")).status_code == 201
        assert c.post("/api/studio/agents", headers=h, json=_agent("Bid Writer")).status_code == 201
        third = c.post("/api/studio/agents", headers=h, json=_agent("One Too Many"))
        assert third.status_code == 402 and third.json()["limit"] == "custom_agents"
