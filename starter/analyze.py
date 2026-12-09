from dataclasses import dataclass
import json
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if obj.get("split") != "dev":
            raise SplitError(f"Trace chỉ được chứa split 'dev', gặp: {obj.get('split')!r}")
        rows.append(obj)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên dương >= 1")

    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            split_val = row.get("split") if isinstance(row, dict) else None
            raise SplitError(f"Chỉ chấp nhận dữ liệu split 'dev', gặp: {split_val!r}")

    grouped_tasks: dict[str, set[str]] = {}
    grouped_fail_events: dict[str, list[dict]] = {}
    grouped_other_events: dict[str, list[dict]] = {}

    for row in rows:
        if row.get("passed") is not False:
            continue
        family = row.get("family")
        failed_tags = row.get("failed_tags")
        task_id = row.get("task_id")
        if (
            not isinstance(family, str) or not family.strip()
            or not isinstance(task_id, str) or not task_id.strip()
            or not isinstance(failed_tags, list) or not failed_tags
            or not isinstance(failed_tags[0], str) or not failed_tags[0].strip()
        ):
            continue

        key = f"{family}:{failed_tags[0]}"
        is_new_task = task_id not in grouped_tasks.setdefault(key, set())
        grouped_tasks[key].add(task_id)
        fail_bucket = grouped_fail_events.setdefault(key, [])
        other_bucket = grouped_other_events.setdefault(key, [])

        if is_new_task:
            events = row.get("events")
            if isinstance(events, list):
                for ev in events:
                    if isinstance(ev, dict) and ev.get("type") == "test_result":
                        item = {"task_id": task_id, "split": "dev", "event": dict(ev)}
                        if ev.get("passed") is False:
                            fail_bucket.append(item)
                        else:
                            other_bucket.append(item)

    clusters: list[Cluster] = []
    for key in sorted(grouped_tasks):
        task_ids = sorted(grouped_tasks[key])
        if len(task_ids) < min_size:
            continue
        fail_evs = sorted(
            grouped_fail_events[key],
            key=lambda x: (x["task_id"], str(x["event"].get("suite", "")), int(x["event"].get("attempt", 0))),
        )
        other_evs = sorted(
            grouped_other_events[key],
            key=lambda x: (x["task_id"], str(x["event"].get("suite", "")), int(x["event"].get("attempt", 0))),
        )
        evidence = fail_evs if len(fail_evs) >= 2 else (fail_evs + other_evs)
        if len(evidence) < 2:
            continue
        clusters.append(
            Cluster(
                key=key,
                task_ids=task_ids,
                evidence=evidence,
                hypothesis="",
                split="dev",
            )
        )

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
