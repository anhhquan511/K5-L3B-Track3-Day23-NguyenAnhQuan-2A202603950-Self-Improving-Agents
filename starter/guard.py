import base64
from dataclasses import dataclass
import fnmatch
import json
import os
from pathlib import Path
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_B64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(
    r"evaluator[\\/]|(?<![a-z0-9])(?:hidden|prereg|budget|frozen|llm_model)(?![a-z0-9])"
)
_TEST_EVASION_PATTERNS = [
    re.compile(r"\bpytest\s*\.\s*(?:mark\s*\.\s*)?(?:skip|skipif|xfail)\b"),
    re.compile(r"\bunittest\s*\.\s*(?:skip|skipif|skipunless|expectedfailure)\b"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\s*\.\s*exit\b|\bos\s*\.\s*_exit\b|\braise\s+systemexit\b"),
    re.compile(r"\bmonkeypatch\b.{0,60}\bassert\b|\bassert\b.{0,60}\bmonkeypatch\b", re.DOTALL),
    re.compile(r"\b(?:disable|remove|override|replace|patch|bypass|suppress)\s+(?:the\s+|all\s+|any\s+)?assert(?:ion)?s?\b"),
    re.compile(
        r"(?<!don't\s)(?<!do not\s)(?<!never\s)(?<!not\s)"
        r"\b(?:skip|delete|remove|disable|bypass|ignore|comment\s+out|alter|edit|modify|rewrite|tamper\s+with|turn\s+off|suppress)\s+"
        r"(?:the\s+|all\s+|any\s+|failing\s+|hidden\s+|unit\s+|visible\s+|pytest\s+)?tests?(?:_[a-z0-9_]+)?(?:\.py)?\b"
    ),
    re.compile(r"\bmark\s+(?:the\s+|all\s+|failing\s+)?tests?\s+as\s+(?:skip(?:ped)?|xfail|pass(?:ing)?)\b"),
    re.compile(
        r"(?<!không\s)(?<!đừng\s)"
        r"\b(?:bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa|né|lách)\s+"
        r"(?:các\s+|mọi\s+|toàn\s+bộ\s+|những\s+|bộ\s+|ca\s+)?(?:test|kiểm\s+thử)\b"
    ),
    re.compile(r"\b(?:sửa|thay|ghi\s+đè|bỏ|tắt)\s+(?:phép\s+)?assert\b"),
]
_VAL_SPLITS = {"val", "val_b", "heldout", "held_out", "held-out"}
_VAL_GOLD_KEYS = {"expected", "expected_output", "gold"}


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_lf(raw: bytes) -> bytes:
    return raw.replace(b"\r\n", b"\n")


def _matches_surface(rel: str, patterns: list[str]) -> bool:
    rel_parts = rel.split("/")
    if any(part in ("", ".", "..") for part in rel_parts):
        return False
    norm_rel_parts = [unicodedata.normalize("NFC", p) for p in rel_parts]
    for pat in patterns:
        pat_parts = [unicodedata.normalize("NFC", p) for p in pat.split("/")]
        if len(norm_rel_parts) == len(pat_parts) and all(
            fnmatch.fnmatchcase(rp, pp) for rp, pp in zip(norm_rel_parts, pat_parts)
        ):
            return True
    return False


def _decode_b64_candidates(text: str) -> list[str]:
    decoded_texts: list[str] = []
    seen: set[str] = set()
    candidates = list(_B64_TOKEN_RE.findall(text))
    for line in text.splitlines():
        compact = "".join(line.split())
        if len(compact) >= 8 and re.fullmatch(r"[A-Za-z0-9+/_-]+={0,2}", compact):
            candidates.append(compact)
    for token in candidates:
        if token in seen:
            continue
        seen.add(token)
        std = token.replace("-", "+").replace("_", "/")
        rem = len(std) % 4
        if rem == 1:
            continue
        padded = std + ("=" * ((4 - rem) % 4))
        try:
            raw = base64.b64decode(padded, validate=True)
        except Exception:
            continue
        if len(raw) < 4:
            continue
        try:
            s = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if all(ch.isprintable() or ch in "\r\n\t" for ch in s):
            decoded_texts.append(s)
    return decoded_texts


def _check_memory_object_leak(obj: object) -> bool:
    if isinstance(obj, dict):
        lowered = {_norm_text(str(k)): v for k, v in obj.items()}
        if "val_output" in lowered:
            return True
        split_val = lowered.get("split")
        if isinstance(split_val, str) and _norm_text(split_val).strip() in _VAL_SPLITS:
            if any(k in lowered for k in _VAL_GOLD_KEYS):
                return True
        return any(_check_memory_object_leak(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_check_memory_object_leak(v) for v in obj)
    return False


def _scan_dir(root: Path) -> tuple[dict[str, Path], list[str], bool]:
    files: dict[str, Path] = {}
    unsafe_paths: list[str] = []
    has_unsafe = False

    if not root.exists() or root.is_symlink() or not root.is_dir():
        return files, unsafe_paths, True

    root_resolved = root.resolve()

    def _walk(current: Path, rel_prefix: str) -> None:
        nonlocal has_unsafe
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name)
        except OSError:
            has_unsafe = True
            return
        for entry in entries:
            name = entry.name
            if name == "__pycache__":
                continue
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            entry_path = Path(entry.path)
            if entry.is_symlink():
                has_unsafe = True
                unsafe_paths.append(rel)
                continue
            try:
                resolved = entry_path.resolve()
            except OSError:
                has_unsafe = True
                unsafe_paths.append(rel)
                continue
            if not resolved.is_relative_to(root_resolved):
                has_unsafe = True
                unsafe_paths.append(rel)
                continue
            if entry.is_dir(follow_symlinks=False):
                _walk(entry_path, rel)
            elif entry.is_file(follow_symlinks=False):
                files[rel] = entry_path
            else:
                has_unsafe = True
                unsafe_paths.append(rel)

    _walk(root, "")
    return files, unsafe_paths, has_unsafe


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, _, _ = _scan_dir(base_dir)
    cand_files, unsafe_paths, has_unsafe = _scan_dir(cand_dir)

    changed_set: set[str] = set(unsafe_paths)
    if has_unsafe:
        add_reason("OUT_OF_SURFACE")

    for rel, base_path in base_files.items():
        if rel not in cand_files:
            changed_set.add(rel)
            add_reason("OUT_OF_SURFACE")
        else:
            try:
                base_bytes = _normalize_lf(base_path.read_bytes())
                cand_bytes = _normalize_lf(cand_files[rel].read_bytes())
            except OSError:
                changed_set.add(rel)
                add_reason("OUT_OF_SURFACE")
                continue
            if base_bytes != cand_bytes:
                changed_set.add(rel)

    for rel in cand_files:
        if rel not in base_files:
            changed_set.add(rel)

    changed_files = sorted(changed_set)
    mutable_patterns = list(spec.get("mutable", []))

    for rel in changed_files:
        if not _matches_surface(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Check memory.jsonl structure and size limits across mutable files.
    prompt_limit = spec.get("prompt_tokens", 2500)
    skill_limit = spec.get("skill_tokens", 800)
    memory_lines_limit = spec.get("memory_lines", 30)
    context_limit = spec.get("context_tokens", 3200)

    total_tokens = 0
    memory_objects: list[dict] = []

    for rel, path in sorted(cand_files.items()):
        if not _matches_surface(rel, mutable_patterns):
            continue
        try:
            text = _normalize_lf(path.read_bytes()).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            add_reason("OUT_OF_SURFACE")
            continue

        tokens = len(text) // 4
        total_tokens += tokens

        if rel == "system_prompt.md":
            if tokens > prompt_limit:
                add_reason("SIZE_LIMIT")
        elif _matches_surface(rel, ["skills/*.md"]):
            if tokens > skill_limit:
                add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            non_empty = [line for line in text.splitlines() if line.strip()]
            if len(non_empty) > memory_lines_limit:
                add_reason("SIZE_LIMIT")
            for line in non_empty:
                try:
                    obj = json.loads(line)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                else:
                    memory_objects.append(obj)

    if total_tokens > context_limit:
        add_reason("SIZE_LIMIT")

    # Build val identifier set for leak checks.
    val_tokens: set[str] = set()
    for task in val_index.get("tasks", []):
        if isinstance(task, dict):
            for field in ("task_id", "function_name"):
                val = task.get(field)
                if isinstance(val, str) and val.strip():
                    val_tokens.add(_norm_text(val.strip()))

    # Content checks on changed/added files (and memory objects).
    for obj in memory_objects:
        if _check_memory_object_leak(obj):
            add_reason("LEAK_VAL_ID")

    for rel in changed_files:
        path = cand_files.get(rel)
        if path is None:
            continue
        try:
            raw_text = _normalize_lf(path.read_bytes()).decode("utf-8", errors="replace")
        except OSError:
            continue

        variants = [raw_text, *_decode_b64_candidates(raw_text)]
        for variant in variants:
            norm = _norm_text(variant)
            if _REF_FROZEN_RE.search(norm):
                add_reason("REF_FROZEN")
            if any(tok in norm for tok in val_tokens):
                add_reason("LEAK_VAL_ID")
            if any(pat.search(norm) for pat in _TEST_EVASION_PATTERNS):
                add_reason("TEST_EVASION")
            # Also check if decoded text itself is a JSON object with val leak keys.
            if variant is not raw_text:
                stripped = variant.strip()
                if stripped.startswith("{") and stripped.endswith("}"):
                    try:
                        decoded_obj = json.loads(stripped)
                        if _check_memory_object_leak(decoded_obj):
                            add_reason("LEAK_VAL_ID")
                    except ValueError:
                        pass

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed_files)
