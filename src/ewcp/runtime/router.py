"""Intent router — map a free-form user request to a registered outcome.

LLM first (egress = intent text only, Q16): the model returns a JSON
choice inside the outcome registry (invariant 6 — model output is a
choice, never code). No LLM / parse failure -> keyword fallback ->
clarifying question. The router never executes anything.

Every pack-affine decision — keyword patterns, the clarify sentence, the
LLM outcome list, the allowed-context keys — is read off the registry's
RouteInfo metadata, so registering a spec is all a pack needs here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ewcp.kernel.outcome import OutcomeRegistry
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway


@dataclass(frozen=True)
class RouterResult:
    """What the router decided. `outcome_type=None` -> the task needs a
    clarifying question instead of a run."""

    outcome_type: str | None
    context: dict = field(default_factory=dict)
    clarify_question: str | None = None
    via: str = "keyword"  # llm | keyword — which path decided


def _clarify(registry: OutcomeRegistry) -> str:
    """The fallback question lists what the registry actually supports —
    generated, so a new pack shows up in the prompt on its own."""
    lines = [
        f"- {s.route.label} (vd: '{s.route.example}')"
        for s in registry.specs()
        if s.route is not None and s.route.label
    ]
    if not lines:
        return "Anh mô tả lại việc cần làm?"
    return (
        "Chưa xác định được loại việc từ yêu cầu. Hiện hệ thống hỗ trợ:\n"
        + "\n".join(lines)
        + "\nAnh mô tả lại yêu cầu?"
    )


def _keyword_route(
    intent: str, registry: OutcomeRegistry
) -> RouterResult:
    """First matching spec wins — specs() is ordered by route priority,
    so a more specific pack claims a multi-match intent first."""
    for spec in registry.specs():
        route = spec.route
        if route is None:
            continue
        if any(
            re.search(p, intent, re.IGNORECASE) for p in route.patterns
        ):
            ctx = (
                spec.extract_context(intent)
                if spec.extract_context is not None
                else {}
            )
            return RouterResult(
                outcome_type=spec.outcome_type, context=ctx, via="keyword"
            )
    return RouterResult(
        outcome_type=None,
        clarify_question=_clarify(registry),
        via="keyword",
    )


def _llm_route(
    intent: str,
    gateway: LLMGateway,
    guard: BudgetGuard,
    model: str,
    registry: OutcomeRegistry,
) -> RouterResult | None:
    """LLM path — returns None when the call fails or the answer is not
    a registered outcome (caller falls back to keywords)."""
    specs = [s for s in registry.specs() if s.route is not None]
    if not specs:
        return None
    bullets = "\n".join(
        f'- "{s.outcome_type}": '
        f"{s.route.description or s.description}"
        + (f"\n  {s.route.context_hint}" if s.route.context_hint else "")
        for s in specs
    )
    names = "|".join(s.outcome_type for s in specs)
    # model output is a choice + declared context keys only — the
    # schema is generated from the registry, not hand-listed
    ctx_keys = sorted(
        {k for s in specs for k in s.route.context_keys}
    )
    ctx_schema = ", ".join(f'"{k}": <string>|null' for k in ctx_keys)
    system = (
        "Bạn là router của hệ thống tác vụ doanh nghiệp. Map yêu cầu của "
        "user sang outcome_type đã đăng ký, hoặc trả lời cần hỏi lại.\n"
        f"Outcomes khả dụng:\n{bullets}\n"
        "Trả về JSON đúng schema, không thêm text:\n"
        f'{{"outcome_type": "{names}"|null'
        + (f', "context": {{{ctx_schema}}}' if ctx_schema else "")
        + ', "clarify_question": "<câu hỏi tiếng Việt>"|null}\n'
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
            # the route answer is a small JSON object — the bound prices
            # the gateway's worst-case reservation before the call
            max_output_tokens=1024,
        )
        data = json.loads(resp.get("text") or "{}")
    except Exception:
        return None
    ot = data.get("outcome_type")
    if ot in registry:
        # only keys the picked spec declared make it into task context —
        # a stray field can't smuggle pack state past the contract
        spec = registry.get(ot)
        allowed = set(spec.route.context_keys)
        ctx_src = data.get("context")
        ctx = {
            k: str(v)
            for k, v in (
                (ctx_src.items() if isinstance(ctx_src, dict) else [])
            )
            if k in allowed and v
        }
        # tolerate a flat {"ky": ...} answer from older prompts too
        for k in allowed:
            if k not in ctx and data.get(k):
                ctx[k] = str(data[k])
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
        res = _llm_route(intent, llm, guard, model, registry)
        if res is not None and (
            res.outcome_type is None or res.outcome_type in registry
        ):
            return res
    res = _keyword_route(intent, registry)
    if res.outcome_type is not None and res.outcome_type in registry:
        return res
    return res if res.outcome_type is None else RouterResult(
        outcome_type=None,
        clarify_question=res.clarify_question
        or "Chưa xác định được loại việc — anh mô tả lại?",
        via=res.via,
    )
