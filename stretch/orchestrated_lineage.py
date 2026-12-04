"""S11: lineage cấp orchestrator. Mô phỏng sự kiện mà provider OpenLineage của Airflow 3 phát ra.

Một DAG run có job tên dag_id, jobType DAG. Mỗi task có job tên "{dag_id}.{task_id}", jobType TASK,
và facet parent trỏ về DAG run (root cũng là DAG run). Nhờ đó Marquez/DataHub nối task với DAG.
Hằng số và hàm kiểm nằm ở stretch/ol_facets.py; runId dùng lib.clock.run_id(batch, job).
"""

from collections import defaultdict
from datetime import timedelta

from lib.clock import parse_utc, run_id, utc
from lib.runevent import NAMESPACE, PRODUCER, RUN_SCHEMA
from stretch.ol_facets import JOB_TYPE_SCHEMA, PARENT_SCHEMA


def dag_run_events(dag_id: str, logical_date: str, tasks: list, failed_task: str | None = None) -> list:
    """Nhận dag_id, logical_date UTC dạng "...Z", danh sách task theo thứ tự chạy
    [{"task_id", "inputs": [tên dataset], "outputs": [tên dataset]}] và task lỗi (nếu có).
    Trả danh sách RunEvent 2-0-2 theo thứ tự thời gian:
    DAG START, rồi mỗi task START và COMPLETE (task lỗi phát FAIL, các task sau không chạy),
    cuối cùng DAG COMPLETE hoặc FAIL.

    Quy ước:
    - batch = "{dag_id}/{logical_date}"; runId = run_id(batch, tên job).
    - eventTime = logical_date + i giây, i là chỉ số sự kiện trong danh sách (0, 1, 2, ...).
    - job.facets.jobType: processingType "BATCH", integration "AIRFLOW", jobType "DAG" hoặc "TASK".
    - Sự kiện task có run.facets.parent: run.runId và job của DAG, root cũng trỏ về DAG run.
    - Dataset dùng namespace NAMESPACE, facets rỗng. Sự kiện DAG không có inputs/outputs.
    Mọi facet có _producer = PRODUCER và _schemaURL đúng phiên bản. validate_full phải qua.

    Khi bị kẹt, xem docs/STRETCH.md mục S11 và tài liệu Airflow OpenLineage "Job hierarchy".
    """
    start = parse_utc(logical_date)
    batch = f"{dag_id}/{logical_date}"
    dag_run = run_id(batch, dag_id)
    events = []

    def job_type(kind):
        return {"_producer": PRODUCER, "_schemaURL": JOB_TYPE_SCHEMA,
                "processingType": "BATCH", "integration": "AIRFLOW", "jobType": kind}

    def emit(event_type, job_name, kind, inputs=(), outputs=(), parent=False):
        run_facets = {}
        if parent:
            ref = {"run": {"runId": dag_run}, "job": {"namespace": NAMESPACE, "name": dag_id}}
            run_facets["parent"] = {"_producer": PRODUCER, "_schemaURL": PARENT_SCHEMA, **ref, "root": dict(ref)}
        events.append({
            "eventType": event_type,
            "eventTime": utc(start + timedelta(seconds=len(events))),
            "producer": PRODUCER,
            "schemaURL": RUN_SCHEMA + "#/$defs/RunEvent",
            "run": {"runId": run_id(batch, job_name), "facets": run_facets},
            "job": {"namespace": NAMESPACE, "name": job_name, "facets": {"jobType": job_type(kind)}},
            "inputs": [{"namespace": NAMESPACE, "name": n, "facets": {}} for n in inputs],
            "outputs": [{"namespace": NAMESPACE, "name": n, "facets": {}} for n in outputs],
        })

    emit("START", dag_id, "DAG")
    failed = False
    for task in tasks:
        name = f"{dag_id}.{task['task_id']}"
        data = dict(inputs=task.get("inputs", []), outputs=task.get("outputs", []), parent=True)
        emit("START", name, "TASK", **data)
        if task["task_id"] == failed_task:
            emit("FAIL", name, "TASK", **data)
            failed = True
            break
        emit("COMPLETE", name, "TASK", **data)
    emit("FAIL" if failed else "COMPLETE", dag_id, "DAG")
    return events


def derive_task_graph(events: list) -> list:
    """Nhận danh sách sự kiện do dag_run_events tạo.
    Chỉ xét sự kiện COMPLETE của task (có facet parent). Một cạnh nối task A → task B khi một output
    của A là input của B và cả hai cùng DAG run. Trả [{"upstream", "downstream", "dataset"}]
    với upstream/downstream là tên job, sắp theo (upstream, downstream, dataset).
    """
    done = defaultdict(list)
    for event in events:
        parent = event["run"]["facets"].get("parent")
        if event["eventType"] == "COMPLETE" and parent:
            done[parent["run"]["runId"]].append(event)
    edges = set()
    for group in done.values():
        for up in group:
            for down in group:
                if up is down:
                    continue
                for output in up["outputs"]:
                    if any(i["name"] == output["name"] for i in down["inputs"]):
                        edges.add((up["job"]["name"], down["job"]["name"], output["name"]))
    return [{"upstream": a, "downstream": b, "dataset": d} for a, b, d in sorted(edges)]
