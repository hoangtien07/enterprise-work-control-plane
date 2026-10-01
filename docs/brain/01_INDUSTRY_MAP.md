# 01 — Industry map: ngành agent đang ở đâu

Chưng cất từ corpus wave-1 (`docs/research/findings/`, ~470 nguồn) và
wave-2 (`docs/research/findings-tech/`, ~365 nguồn). Đây là bản đồ
"ai tin gì, vì sao" — chi tiết số liệu tra ở digest tương ứng.

## Các kỳ phát triển (timeline)

| Kỳ | ~Thời gian | Đặc trưng | Bài học còn lại |
|---|---|---|---|
| Chat LLM | 2022–23 | prompt → text | LLM là engine, không phải product |
| Tool use | 2023–24 | function calling, ReAct | output = lựa chọn trong tập đã index, không phải code |
| Agent loop | 2024–25 | OpenAI Agents SDK, Claude SDK, OpenHands, SWE-agent, Codex | loop hội tụ về 1 dạng; khác biệt chỉ 4 trục (xem 02) |
| Framework/graph | 2024–25 | LangGraph, AutoGen, CrewAI | orchestration hữu ích, framework-lockin gây "80% → start over" [nguồn: design-rationale.md] |
| Durable execution | 2025 | Temporal, DBOS, Restate | failure-handling = 2/3 codebase nếu tự viết; đưa xuống infra |
| Enterprise binding | 2025–26 | Entra Agent ID, Workday ASU, Stripe ACP, permission@data-layer | identity + permission + audit = table stakes |
| Outcome verification | đang nổi | τ-bench end-state check, evidence bundles | **whitespace** — chưa ai sở hữu lớp verify-outcome |

## Sự thật hội tụ (convergent — mọi lab đều đi tới)

1. **Một agent loop duy nhất.** Mọi production system khác nhau ở
   action space, state model, subagent-as-tool, error taxonomy —
   loop thì giống nhau. → loop đã commoditize; đừng đầu tư vào loop.
2. **Context engineering là bottleneck #1**, không phải model IQ:
   prompt 300-token tập trung thắng context 113K (Chroma); 11/13
   models <50% accuracy @32K tokens (NoLiMa). [context-memory-engineering.md]
3. **Multi-agent = mua parallel reasoning bằng token.** ~4× tokens
   (agent) / ~15× (multi) vs chat; +80–90% trên task parallelizable
   nhưng −39→−70% trên sequential (Google 180-config study).
   Writes phải single-threaded hoặc keyed-serialized. [single-vs-multiagent.md]
4. **Workflow trước, agent sau.** Đặt LLM vào cạnh của workflow
   deterministic thay vì để agent tự do end-to-end — vì compounding
   errors (mỗi step 95% → 20 step ≈ 36%). [design-rationale.md]
5. **Permission enforce ở data/capability layer, không ở prompt.**
   CaMeL/Google: capability tokens kiểm tra tại chỗ dữ liệu chảy,
   prompt-injection không thể leo thang. [protocols-standards.md]
6. **Verify end-state, không tin self-report.** τ-bench chấm bằng
   hash state cuối; agent tự báo "xong" thường xuyên sai.
   [approval-eval-mechanics.md]
7. **Human-in-loop = durable wait.** Approval là typed contract
   fail-closed (Stripe ACP: timeout 4s → decline), chờ bằng durable
   timer/signal chứ không phải prompt. [durable-execution.md]
8. **Agent identity = table stakes.** Entra Agent ID, Workday ASU,
   Odoo bot user — mọi hành động gán vào principal có audit.
   [enterprise-binding-internals.md]
9. **Open-weights ≈ frontier trên bounded task** ở ~1/10 giá
   ($0.073 vs $0.754/instance SWE-bench). → giá model không phải
   moat, cũng không phải rào cản. [benchmarks-completion-cost.md]

## Điểm còn tranh luận (contested — đừng chọn sớm)

- **Code-as-action vs JSON tool calls** (OpenHands vs OpenAI SDK).
- **Event-sourced state vs mutable message list** (OpenHands V1 vs
  phần còn lại).
- **Multi-agent có đáng không**: Anthropic dùng cho research;
  Cognition/Windsurf khuyên không dùng cho coding.
- **LLM judge vs deterministic check** — chưa có số liệu kết luận
  cho domain ERP (→ spike S7).
- **Framework vs hand-rolled**: "80% → start over" của nhiều team
  vs productivity ban đầu của framework.

## Frontier đang cược vào gì (để biết ta không cần đua)

- **OpenAI**: hosted agent primitives (Agents SDK + tools +
  structured outputs); bỏ SWE-bench Verified vì contamination →
  đẩy eval chống-contamination. Cược: platform + distribution.
- **Anthropic**: Claude Agent SDK, Skills, `define_outcome`+grader,
  MCP làm boundary chuẩn. Cược: model quality + protocol.
- **Google**: A2A protocol, ADK, long-context. Cược: interop +
  context scale.
- **Microsoft**: Entra Agent ID + Copilot Studio + governance.
  Cược: enterprise identity/admin rails.
- **Meta-observation**: labs đua nhau ở substrate, tools, identity —
  KHÔNG đua ở loop (commoditized) và KHÔNG đua ở outcome
  verification (chưa có chủ). → vị trí của ta: không đua nghiên cứu
  với frontier; consume họ như replaceable dependency, đầu tư vào
  lớp verification + domain validators + correction data.

## Số liệu cần nhớ (để detect khi bị thổi phồng)

- Coding: ~75–80% SWE-bench Verified (đã contaminated); open-weights
  ngang frontier @1/10 giá. Long-horizon: OSWorld 2.0 chỉ 20.6%.
- Consistency: τ-bench pass^1 69% → pass^4 46% (mất ổn định khi chạy
  lại). → performance đo được ≠ quyền được giao.
- Cost: Terminal-Bench $7–29/task frontier. Vendor claim 84–90% vs
  independent 55–65% cùng task — luôn hỏi benchmark nào, ai đo.
- Failure: context rot + long-horizon compounding + self-report
  sai là 3 cơ chế chết chính. [failure-analysis.md]
