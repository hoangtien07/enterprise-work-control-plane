"""Intent router — map a free-form user request to a registered outcome.

LLM first (egress = intent text only, Q16): the model returns a JSON
choice inside the outcome registry (invariant 6 — model output is a
choice, never code). No LLM / parse failure -> keyword fallback ->
clarifying question. The router never executes anything.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ewcp.kernel.outcome import OutcomeRegistry
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway

_KY_RE = re.compile(
    r"(\d{4})-(\d{1,2})|(\d{1,2})[/\-](\d{4})|"
    r"(?:tháng|kỳ|ky)\s*(\d{1,2})(?!\d)(?:\s*năm?\s*(\d{4}))?",
    re.IGNORECASE,
)
_MST_RE = re.compile(r"\b\d{10,13}\b")
_INVOICE_RE = re.compile(r"đối soát|hoá đơn|hóa đơn|invoice", re.IGNORECASE)
_DOSSIER_RE = re.compile(
    r"hồ sơ|chứng từ|dossier|lô hàng|tờ khai|packing|manifest|hawb",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouterResult:
    """What the router decided. `outcome_type=None` -> the task needs a
    clarifying question instead of a run."""

    outcome_type: str | None
    context: dict = field(default_factory=dict)
    clarify_question: str | None = None
    via: str = "keyword"  # llm | keyword — which path decided


def _keyword_route(intent: str) -> RouterResult:
    if _DOSSIER_RE.search(intent):
        return RouterResult(outcome_type="dossier_check", via="keyword")
    if _INVOICE_RE.search(intent):
        ctx: dict = {}
        m = _KY_RE.search(intent)
        if m:
            if m.group(1):  # YYYY-MM
                yyyy, mm = m.group(1), m.group(2)
            elif m.group(3):  # MM/YYYY
                mm, yyyy = m.group(3), m.group(4)
            else:  # "tháng/kỳ MM [năm YYYY]"
                mm, yyyy = m.group(5), m.group(6)
            if yyyy and mm:
                ctx["ky"] = f"{yyyy}-{int(mm):02d}"
        mst = _MST_RE.search(intent)
        if mst:
            ctx["mst_doanh_nghiep"] = mst.group(0)
        return RouterResult(
            outcome_type="invoice_recon", context=ctx, via="keyword"
        )
    return RouterResult(
        outcome_type=None,
        clarify_question=(
            "Chưa xác định được loại việc từ yêu cầu. Hiện hệ thống hỗ "
            "trợ: đối soát hóa đơn với sổ sách (vd: 'đối soát hóa đơn "
            "tháng 9'); kiểm tra hồ sơ chứng từ lô hàng (vd: 'kiểm tra "
            "hồ sơ chứng từ lô hàng'). Anh mô tả lại yêu cầu?"
        ),
        via="keyword",
    )


def _llm_route(
    intent: str, gateway: LLMGateway, guard: BudgetGuard, model: str
) -> RouterResult | None:
    """LLM path — returns None when the call fails or the answer is not
    a registered outcome (caller falls back to keywords)."""
    system = (
        "Bạn là router của hệ thống tác vụ doanh nghiệp. Map yêu cầu của "
        "user sang outcome_type đã đăng ký, hoặc trả lời cần hỏi lại.\n"
        "Outcomes khả dụng:\n"
        '- invoice_recon: đối soát hóa đơn đầu vào một kỳ với sổ kế toán\n'
        "- dossier_check: kiểm tra hồ sơ chứng từ của một lô hàng "
        "(CI, PKL, HAWB manifest, tờ khai hải quan, debit note)\n"
        "Trả về JSON đúng schema, không thêm text:\n"
        '{"outcome_type": "invoice_recon"|"dossier_check"|null, '
        '"ky": "YYYY-MM"|null, '
        '"mst_doanh_nghiep": "<10-13 digits>"|null, '
        '"clarify_question": "<câu hỏi tiếng Việt>"|null}\n'
        "Chỉ chọn outcome_type=null khi yêu cầu không thuộc outcome nào."
    )
    try:
        resp = gateway.complete(
            guard,
            model=model,
            messages=[
                {"role": "user", "content": f"{system}\n\nYêu cầu: {intent}"}
            ],
            json_mode=True,
        )
        data = json.loads(resp.get("text") or "{}")
    except Exception:
        return None
    ot = data.get("outcome_type")
    if ot in {"invoice_recon", "dossier_check"}:
        ctx = {
            k: v
            for k, v in (
                ("ky", data.get("ky")),
                ("mst_doanh_nghiep", data.get("mst_doanh_nghiep")),
            )
            if v
        }
        return RouterResult(outcome_type=ot, context=ctx, via="llm")
    if data.get("clarify_question"):
        return RouterResult(
            outcome_type=None,
            clarify_question=str(data["clarify_question"]),
            via="llm",
        )
    return None


def route_intent(
    intent: str,
    registry: OutcomeRegistry,
    llm: LLMGateway | None = None,
    guard: BudgetGuard | None = None,
    model: str = "gemini-3.5-flash",
) -> RouterResult:
    """Route a user intent to a registered outcome. Registry validation is
    the last word — even an LLM answer is dropped if it names an
    outcome the registry doesn't know."""
    if llm is not None and guard is not None:
        res = _llm_route(intent, llm, guard, model)
        if res is not None and (
            res.outcome_type is None or res.outcome_type in registry
        ):
            return res
    res = _keyword_route(intent)
    if res.outcome_type is not None and res.outcome_type in registry:
        return res
    return res if res.outcome_type is None else RouterResult(
        outcome_type=None,
        clarify_question=res.clarify_question
        or "Chưa xác định được loại việc — anh mô tả lại?",
        via=res.via,
    )
