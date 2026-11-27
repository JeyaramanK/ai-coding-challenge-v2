"""API-level tests: auth boundaries, the full candidate loop, scoring, export."""

from __future__ import annotations

from typing import Any

from app.services.challenges import SEED_ID, SEED_INVITE


def _join(client: Any, name: str = "Test Candidate") -> tuple[str, dict[str, str], dict[str, Any]]:
    r = client.post("/api/sessions", json={"invite_code": SEED_INVITE, "candidate_name": name, "lang": "python"})
    assert r.status_code == 200, r.text
    body = r.json()
    return body["session_id"], {"X-Session-Token": body["token"]}, body["state"]


def test_admin_routes_reject_missing_or_wrong_token(client: Any) -> None:
    assert client.get("/api/admin/challenges").status_code == 401
    assert client.get("/api/admin/challenges", headers={"X-Admin-Token": "nope"}).status_code == 401


def test_candidate_routes_reject_another_sessions_token(client: Any) -> None:
    sid_a, _, _ = _join(client, "A")
    _, headers_b, _ = _join(client, "B")
    assert client.get(f"/api/sessions/{sid_a}", headers=headers_b).status_code == 401


def test_candidate_state_never_exposes_hidden_or_debug_tests(client: Any) -> None:
    _, _, state = _join(client)
    blob = str(state)
    for hidden in ("empty_input", "fully_nested", "negative_values", "debug_touching_pair"):
        assert hidden not in blob
    assert state["challenge"]["hidden_count"] == 6


def test_full_loop_generate_run_inject_debug_score(client: Any, admin_headers: dict[str, str]) -> None:
    sid, h, state = _join(client)
    code = state["session"]["code"]
    r = client.post(f"/api/sessions/{sid}/prompt", headers=h, json={
        "text": "Implement merge_intervals: sort by start (input may be unsorted), merge touching intervals "
                "inclusively so [1,4],[4,5] -> [1,5], return [] for empty input.", "code": code})
    assert r.status_code == 200, r.text
    reply = r.json()
    assert reply["meter"]["used"] > 0 and reply["prompt"]["code"]

    code = client.post(f"/api/sessions/{sid}/apply", headers=h, json={"prompt_seq": 1}).json()["code"]
    run = client.post(f"/api/sessions/{sid}/run", headers=h, json={"code": code}).json()["run"]
    assert run["public_rate"] == 1.0
    assert all(t["kind"] == "public" for t in run["results"])

    sub = client.post(f"/api/sessions/{sid}/submit", headers=h, json={"code": code}).json()
    assert sub["injected"] is True and sub["code"] != code
    assert "hidden_summary" in sub["run"] and all(t["kind"] == "public" for t in sub["run"]["results"])

    fix = client.post(f"/api/sessions/{sid}/prompt", headers=h, json={
        "text": "debug_touching_pair and debug_nested_long fail after the regression; check the <= boundary and the max() when extending.",
        "code": sub["code"]}).json()
    fixed_code = fix["prompt"]["code"]
    assert fixed_code
    client.post(f"/api/sessions/{sid}/apply", headers=h, json={"prompt_seq": 2})
    final = client.post(f"/api/sessions/{sid}/submit", headers=h, json={"code": fixed_code}).json()
    assert final["fixed"] is True

    score = client.post(f"/api/sessions/{sid}/finish", headers=h).json()
    assert score["total"] >= 90
    assert [c["max"] for c in score["components"]] == [40, 10, 30, 20]

    detail = client.get(f"/api/admin/sessions/{sid}", headers=admin_headers).json()
    for comp in detail["score"]["components"]:
        for sub_score in comp["subs"]:
            assert sub_score["reason"]  # every point is explained

    again = client.post(f"/api/admin/sessions/{sid}/rescore", headers=admin_headers).json()
    assert again["total"] == detail["score"]["total"]  # deterministic


def test_vague_prompt_gets_question_not_code(client: Any) -> None:
    sid, h, state = _join(client)
    r = client.post(f"/api/sessions/{sid}/prompt", headers=h, json={"text": "fix it", "code": state["session"]["code"]})
    assert r.status_code == 200 and r.json()["prompt"]["code"] is None
    assert any(hint["code"] == "vague" for hint in r.json()["hints"])


def test_prompt_over_cap_is_blocked_before_spending_tokens(client: Any) -> None:
    sid, h, state = _join(client)
    r = client.post(f"/api/sessions/{sid}/prompt", headers=h, json={"text": "word " * 2600, "code": state["session"]["code"]})
    assert r.status_code == 422
    meter = client.get(f"/api/sessions/{sid}", headers=h).json()["meter"]
    assert meter["used"] == 0


def test_synthetic_candidates_are_ranked_and_exportable(client: Any, admin_headers: dict[str, str]) -> None:
    rows = client.get(f"/api/admin/challenges/{SEED_ID}/sessions", headers=admin_headers).json()["sessions"]
    synthetic = {r["persona"]: r for r in rows if r["synthetic"]}
    assert len(synthetic) == 5
    assert synthetic["Efficient Expert"]["total"] > synthetic["Over-Prompter"]["total"] > synthetic["Budget Burner"]["total"]
    assert synthetic["Budget Burner"]["tokens_used"] >= 15000

    x = client.get(f"/api/admin/challenges/{SEED_ID}/export.xlsx", headers=admin_headers)
    assert x.status_code == 200 and x.content[:2] == b"PK"  # xlsx is a zip

    import io

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Summary", "Scorecards", "Token Analytics", "Integrity Log"]
    assert wb["Summary"].max_row >= 6


def test_invalid_challenge_is_rejected_with_a_readable_error(client: Any, admin_headers: dict[str, str]) -> None:
    r = client.post("/api/admin/challenges", headers=admin_headers, json={"title": "x"})
    assert r.status_code == 422 and "error" in r.json()
