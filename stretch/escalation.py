from datetime import timedelta

from lib.clock import parse_utc, utc


def validate_raci(change_raci: dict) -> dict:
    """Nhận {vai_trò: "A"|"R"|"C"|"I"}. Trả {"valid": bool, "accountable": tên vai trò A hoặc None}.
    Hợp lệ khi có đúng một A và ít nhất một R.
    """
    accountable = [role for role, letter in change_raci.items() if letter == "A"]
    responsible = [role for role, letter in change_raci.items() if letter == "R"]
    one = len(accountable) == 1
    return {"valid": one and bool(responsible), "accountable": accountable[0] if one else None}


def escalation_decision(incident: dict, charter: dict) -> dict:
    """Áp charter cho một sự cố. Trả dict gồm:
    incident_id; decider và exception_approver theo severity; respond_by = detected_at + respond_minutes
    (ISO UTC, hậu tố Z); notify = id consumer đọc ít nhất một cột bị ảnh hưởng, sắp theo id;
    consulted = các vai trò "C" trong change_raci, sắp theo tên;
    evidence = ["results/gate.json", "results/ci/summary.json", "results/lineage/full/events.jsonl"].
    Severity không có trong charter thì báo ValueError.

    Khi bị kẹt, xem Track 5 Ngày 2 (charter) và Ngày 5 (leo thang).
    """
    rules = {rule["severity"]: rule for rule in charter.get("escalation", [])}
    rule = rules.get(incident.get("severity"))
    if rule is None:
        raise ValueError(f"Severity {incident.get('severity')} không có trong charter")
    detected = parse_utc(incident["detected_at"])
    hit = set(incident.get("columns", []))
    return {
        "incident_id": incident["id"],
        "decider": rule["decider"],
        "exception_approver": rule["exception_approver"],
        "respond_by": utc(detected + timedelta(minutes=rule["respond_minutes"])),
        "notify": sorted(c["id"] for c in charter.get("consumers", []) if hit & set(c["columns"])),
        "consulted": sorted(role for role, letter in charter.get("change_raci", {}).items() if letter == "C"),
        "evidence": ["results/gate.json", "results/ci/summary.json", "results/lineage/full/events.jsonl"],
    }
