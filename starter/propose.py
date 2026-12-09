import json
from pathlib import Path
import re
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.contracts import atomic_text
from harness.proposals import Proposal, parse_proposal, write_candidate_record

_EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")
_SKILL_RE = re.compile(r"skills/[\w-]+\.md")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if type(max_cards) is not int or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")
    if not isinstance(clusters, list):
        raise ValueError("clusters phải là danh sách")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ được nhận cụm lỗi từ tập dev")
        for ev_item in cluster.get("evidence", []):
            if isinstance(ev_item, dict) and "split" in ev_item and ev_item["split"] != "dev":
                raise ValueError("Evidence trong cụm lỗi phải thuộc tập dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        summary_events: list[dict] = []
        for ev_item in cluster.get("evidence", []):
            if not isinstance(ev_item, dict):
                continue
            ev = ev_item.get("event")
            if isinstance(ev, dict):
                compact = {k: ev[k] for k in _EVENT_KEYS if k in ev}
                if compact:
                    summary_events.append(compact)
        task_ids = cluster.get("task_ids", [])
        cards.append(
            {
                "key": cluster["key"],
                "count": len(task_ids) if isinstance(task_ids, list) else 0,
                "events": summary_events,
            }
        )

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill_path in sorted(skills_dir.glob("*.md"), key=lambda p: p.name):
            if skill_path.is_file() and not skill_path.is_symlink():
                config[f"skills/{skill_path.name}"] = skill_path.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    system_msg = (
        "You improve a bugfix agent configuration using only summarized dev failure clusters. "
        "Return strictly one JSON object with keys: change_type (edit_prompt|add_skill|add_memory), "
        "target_file, content, target_cluster, hypothesis, predicted_delta_pp, predicted_token_change_pct. "
        "Make exactly one focused, minimal change within the allowed mutable surface."
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)

    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")
    if not isinstance(proposal, Proposal):
        raise ValueError("proposal phải là đối tượng Proposal")
    if not isinstance(proposal.content, str) or not proposal.content.strip():
        raise ValueError("Nội dung đề xuất không được rỗng")

    kind = proposal.change_type
    target = proposal.target_file

    if kind == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        before = (base_dir / target).read_text(encoding="utf-8")
        after = proposal.content if proposal.content.endswith("\n") else proposal.content + "\n"
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi prompt không có khác biệt so với bản gốc")
    elif kind == "add_skill":
        if not _SKILL_RE.fullmatch(target):
            raise ValueError("add_skill chỉ được tạo tệp skills/<name>.md")
        if (base_dir / target).exists():
            raise ValueError(f"Tệp skill đã tồn tại: {target}")
        before = ""
        after = proposal.content if proposal.content.endswith("\n") else proposal.content + "\n"
    elif kind == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ được nối vào memory.jsonl")
        new_lines = [line.strip() for line in proposal.content.strip().splitlines() if line.strip()]
        if not (1 <= len(new_lines) <= 5):
            raise ValueError("add_memory cần từ 1 đến 5 dòng JSON object")
        for line in new_lines:
            if not isinstance(json.loads(line), dict):
                raise ValueError("Mỗi dòng memory phải là JSON object")
        before = (base_dir / target).read_text(encoding="utf-8")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "".join(line + "\n" for line in new_lines)
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi memory rỗng")
    else:
        raise ValueError(f"change_type không hợp lệ: {kind!r}")

    shutil.copytree(base_dir, out_dir)
    atomic_text(out_dir / target, after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
