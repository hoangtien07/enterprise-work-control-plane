"""Prompt builders for the general lane (spec 005 §2.5).

The model never sees kernel objects — prompts are plain Vietnamese text
describing the file protocol. `state_projection` renders TaskState
compactly so a resumed attempt reads its own memory back in ~60 lines.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from ewcp.kernel.contract import AcceptanceContract
    from ewcp.kernel.models import TaskRequest
    from ewcp.kernel.taskstate import TaskState

_FILE_PROTOCOL = """\
## File protocol (bắt buộc)

Workspace của bạn có layout cố định:

- `uploads/` — file người dùng đã gửi (read-only input).
- `outputs/` — đặt deliverable cuối vào đây trước khi declare_done.
- `ewcp/catalog.json` — danh mục capability (tool/skill/pack khả dụng).
- `ewcp/capabilities/<name>.md` — chi tiết từng capability (đọc khi cần).
- `ewcp/state.json` — trạng thái của bạn; CẬP NHẬT mỗi khi xong một bước.
- `ewcp/inbox/` — kernel trả lời vào đây (đọc trước khi hỏi lại).
- `ewcp/outbox/` — KÊNH DUY NHẤT bạn báo về kernel: ghi file
  `ewcp/outbox/<NNN>-<type>.json` với `{"id","type","payload"}`.

Envelope `type` hợp lệ:
- `propose_contract` — đề xuất tiêu chí nghiệm thu:
  `{"criteria":[{"id","kind","params","required","label"}]}`
  kinds: file_exists{path,base?}, file_opens{path,kind},
  row_count{path,sheet?,min|max|eq},
  totals_reconcile{file,column,expected|expected_file,tolerance},
  formula_check{file,sheet,cell,expect_op,expect_value,tolerance?},
  human_approval{},
  pack_checks_pass{capability,workrun_id?} — yêu cầu sub-run pack đã sealed
- `ask_human` — hỏi người dùng:
  `{"kind":"missing_input"|"option_choice"|"anomaly_confirm","prompt",...}`
- `invoke_capability` — gọi pack governed (kind=pack trong catalog):
  `{"capability":"pack:<outcome_type>","inputs":{"<slot>":"<path>"|[paths]},
   "context":{...}}`. Path trỏ file trong uploads/ outputs/ workspace/.
  Kernel spawn sub-run governed (pipeline + duyệt của riêng nó) và trả
  inbox `{status,run_view,manifest_hash?,deliverable_refs}` —
  status="pending" nghĩa là sub-run chờ người duyệt/nhập: escalate qua
  `ask_human`. Invoke LẠI cùng payload = poll trạng thái, không tạo
  run mới (dedup). Đổi payload mới là invoke mới.
- `declare_done` — báo xong:
  `{"deliverables":[{"path":"outputs/<file>","kind","label"}]}`

KHÔNG ghi đè `ewcp/contract.json` hay `ewcp/catalog.json` — kernel sở hữu.
"""


def state_projection(state: "TaskState", max_lines: int = 60) -> str:
    """Compact TaskState render for the next turn's prompt."""
    if (
        state.goal is None
        and not state.plan
        and not state.facts
        and not state.warnings
    ):
        return ""
    lines: list[str] = []
    if state.goal:
        lines.append(f"Mục tiêu: {state.goal.get('statement','')}")
        ch = state.goal.get("contract_hash")
        if ch:
            lines.append(f"Contract: {ch[:12]}…")
    if state.plan:
        lines.append("Kế hoạch:")
        for i, p in enumerate(state.plan, 1):
            lines.append(f"  {i}. [{p['status']}] {p['step']}")
    if state.facts:
        lines.append("Sự thật đã ghi:")
        for f in state.facts[:12]:
            lines.append(f"  - {f['k']} = {f.get('v','')} ({f['src']})")
    if state.milestones:
        done = sum(1 for m in state.milestones if m["done"])
        lines.append(
            f"Cột mốc: {done}/{len(state.milestones)} hoàn thành"
        )
    for q in state.open_questions[:5]:
        lines.append(f"  Câu hỏi mở: {q}")
    for b in state.blockers[:5]:
        lines.append(f"  ⚠ Blocker: {b}")
    if state.warnings:
        # W1 §3.3: dropped/malformed state.json fields must echo back —
        # a silent drop leaves the agent re-writing the same bad shape
        lines.append(
            "⚠ state.json: kernel đã bỏ qua các field sai dạng "
            "(sửa lại cho đúng schema):"
        )
        for w in state.warnings[:5]:
            lines.append(f"  - {w}")
    return "\n".join(lines[:max_lines])


def plan_prompt(
    task: "TaskRequest",
    *,
    catalog_index: list[dict],
    contract_draft: "AcceptanceContract | None" = None,
    revision_note: str | None = None,
) -> str:
    """Turn message for the PLAN phase — the model must propose an
    acceptance contract (or ask the human) before execution."""
    lines = [
        "# Nhiệm vụ (general lane — không có pack)",
        "",
        f"Yêu cầu: {task.intent}",
        "",
        _FILE_PROTOCOL,
        "",
        "## Bước này phải làm: đề xuất acceptance contract",
        "",
        "Trước khi chạy, bạn PHẢI đề xuất tiêu chí nghiệm thu qua",
        "`ewcp/outbox/<NNN>-propose_contract.json`. Người dùng duyệt xong",
        "kernel mới cho chạy tiếp. Tiêu chí phải ĐO ĐƯỢC trên file thật",
        "(file_exists / file_opens / row_count / totals_reconcile /",
        "formula_check / human_approval).",
    ]
    if catalog_index:
        names = ", ".join(e["name"] for e in catalog_index[:40])
        lines += ["", f"Capability có sẵn: {names}",
                  "(chi tiết: ewcp/capabilities/<name>.md)"]
    if contract_draft is not None:
        lines += [
            "",
            "## Draft contract hiện có (chưa được duyệt)",
            f"version={contract_draft.version}, "
            f"{len(contract_draft.criteria)} tiêu chí",
        ]
    if revision_note:
        lines += ["", f"**Người dùng yêu cầu sửa tiêu chí:** {revision_note}"]
    return "\n".join(lines)


def execute_prompt(
    task: "TaskRequest",
    *,
    state: "TaskState",
    contract: "AcceptanceContract",
) -> str:
    """Turn message for the EXECUTE phase — the contract is approved;
    run the work, then declare_done."""
    from ewcp.kernel.contract import render_criteria_vn

    lines = [
        "# Thực thi (contract đã duyệt)",
        "",
        f"Yêu cầu: {task.intent}",
        "",
        _FILE_PROTOCOL,
        "",
        "## Contract đã duyệt (v%d)" % contract.version,
        render_criteria_vn(contract),
        "",
        "Làm việc để thỏa từng tiêu chí. Đặt deliverable vào `outputs/`",
        "rồi ghi `ewcp/outbox/<NNN>-declare_done.json`. Nếu cần hỏi người",
        "dùng: `ask_human` envelope. Nếu chưa xong: cập nhật state.json",
        "và kết thúc turn — kernel sẽ gọi lại bạn.",
    ]
    proj = state_projection(state)
    if proj:
        lines += ["", "## Trạng thái đã lưu", proj]
    return "\n".join(lines)


def resume_prompt(kind: str) -> str:
    """One-line reason embedded in the next prompt after a pause."""
    return {
        "contract_approved": "Contract vừa được duyệt — chuyển sang thực thi.",
        "inputs_provided": "Người dùng vừa cung cấp input — xem `uploads/`.",
        "answer_received": "Người dùng vừa trả lời — tiếp tục.",
        "interrupted": "Run bị gián đoạn bởi restart — tiếp tục từ checkpoint gần nhất.",
        "continuation": "Tiếp tục từ trạng thái đã lưu.",
    }.get(kind, "Tiếp tục.")


def resume_block(
    kind: str, *, note: str | None = None, checkpoint: str | None = None
) -> str:
    """Resume context appended to a re-driven attempt's first prompt:
    the one-line reason (resume_prompt), the checkpoint the attempt
    re-reads, and the note that triggered the re-drive (an operator
    answer, a resume_run after INTERRUPTED...)."""
    lines = ["## Tiếp tục sau gián đoạn", "", resume_prompt(kind)]
    if checkpoint:
        lines += ["", f"Checkpoint gần nhất: `{checkpoint}`"]
    if note:
        lines += ["", f"Ghi chú: {note}"]
    return "\n".join(lines)
