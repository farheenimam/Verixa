"""A local server that answers like Jira Cloud's create-issue API (REST v3), for the browser tests of gate 3.

    python tests/e2e/fake_jira.py <port>
POST /rest/api/3/issue   basic auth qa@team.test:api-token; any project key; answers {"key": "<KEY>-<n>"}
GET  /_issues            every issue it was sent (for the test's assertions)
POST /_fail?times=n      the next n create calls answer 503 (Jira down)
"""
import base64
import sys

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
issues: list[dict] = []
state = {"fail": 0, "seq": 100}
AUTH = "Basic " + base64.b64encode(b"qa@team.test:api-token").decode()


@app.post("/rest/api/3/issue")
async def create(request: Request):
    if state["fail"] > 0:
        state["fail"] -= 1
        return JSONResponse({"errorMessages": ["Service unavailable"]}, 503)
    if request.headers.get("authorization") != AUTH:
        return JSONResponse({"errorMessages": ["Client must be authenticated to access this resource."]}, 401)
    body = await request.json()
    fields = body.get("fields", {})
    if not fields.get("summary") or fields.get("description", {}).get("type") != "doc":
        return JSONResponse({"errorMessages": [], "errors": {"summary": "required"}}, 400)
    state["seq"] += 1
    key = f"{fields.get('project', {}).get('key', 'X')}-{state['seq']}"
    issues.append({"key": key, "fields": fields})
    return JSONResponse({"id": str(state["seq"]), "key": key}, 201)


@app.get("/_issues")
def listed():
    return issues


@app.post("/_fail")
def fail(times: int = 1):
    state["fail"] = times
    return {"fail": times}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="error")
