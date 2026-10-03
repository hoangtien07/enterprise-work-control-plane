# Repo-base council 2026-10 — chọn base theo spec founder đã chốt

**Spec đã chốt (grill, 2026-10-03):** chat front-door → nghiệp vụ packs đăng ký · mọi stack, chọn theo maturity · governance graft kiểu **sidecar** (agent loop của họ gọi API verify+seal+grants của ta) · yêu cầu maturity đủ 5 trục: agent loop, workbench UI, tenancy/RBAC, observability, marketplace/plugins · license waive cho demo, prod tính sau.

3 scouts độc lập (reports trong thư mục này):

| Report | Phạm vi | Top của riêng nó |
|---|---|---|
| `01-manus-class-agents` | Suna/Kortix, ii-agent, Agent Zero, OWL, OpenManus, agenticSeek, Devika, Bytebot, Skyvern, local-deep-research | ii-agent (Apache-2.0, full product) |
| `02-platform-class` | Dify, Sim, Activepieces, Windmill, n8n, Coze, LangGraph-kit, Letta, +7 kill-list | Dify (product-complete nhất), Sim (kiến trúc khớp nhất) |
| `03-architecture-fit` | 8 candidates đánh theo seam sidecar graft trên code EWCP thật | **deer-flow 2.0** (ExtensionRegistry designed-for-graft) |

## Phát hiện then chốt (đã verify)

- **Suna → Kortix, đổi license ELv2**: cấm hosted/managed service cho third party — cấm đúng mô hình "hosted demo → managed deploy" của ta. Chỉ clone pattern, không base được (`01` §phát hiện 1).
- **OpenHands đã phân mảnh**: GUI=MIT, agent loop=`software-agent-sdk` MIT, tenancy/billing=`OpenHands-Cloud` **PolyForm Free Trial** — full product không còn trong 1 repo OSS.
- **Bytebot archived**, **Flowise archived (EOL 8/2026)**, **AutoGen Studio maintenance-mode** ("not for production"), **Devika/TaskingAI/LangManus chết** — mảng canvas-workflow đang suy giảm; củng cố base = agent-loop + registry, không canvas.
- **License = gate thật của founder**: Dify cấm multi-tenant service, n8n SUL chỉ internal, Activepieces ee-gated đúng phần agent-approval, Kestra RBAC=Enterprise — phần lớn platform "mature" khóa đúng thứ ta cần.

## Verdict

**Winner: deer-flow 2.0 (MIT, ByteDance, 83k★)** — ứng viên duy nhất có extension surface *designed-for sidecar graft*: `ExtensionRegistry` cho extension ngoài đăng ký routers + middlewares + tools + lifecycle hooks qua `plugins:` config — **0 dòng sửa upstream**. `ask_clarification` map gần 1:1 decision kinds của ta (missing_info/approach_choice/risk_confirmation + structured forms đã render sẵn trong frontend). Deploy ~2 proc + sqlite — gần shape single-proc của ta nhất. Nghiệp vụ pack = extension + SKILL.md — đúng chữ "registered packs". Stack: FastAPI gateway + Next.js + sqlite/postgres.

**Runner-up: OpenHands `software-agent-sdk` + `openhands-agent-server`** — `ToolDefinition`/`ToolExecutor` seam sạch, 1 FastAPI proc; nhưng UI là dev-console sai shape cho kế toán, HITL chỉ có confirm/deny → phải tự dựng business surface.

**Product-complete nhất nhưng license chặn: Dify** — đúng hình mẫu nhất (app registry→publish chat→Human Input node→marketplace), nhưng ~13 services + cấm multi-tenant service → chỉ còn đường 1-tenant-1-instance on-prem. ii-agent (Apache-2.0, auth+billing+UI đầy đủ, Python/React) là phương án "full product trong 1 repo" duy nhất — nhưng 3.4k★, velocity chậm, seam mỏng hơn deer-flow.

## Honest caveats

1. deer-flow extension-api mới ra ở bản 2.0 → contract có thể đổi; pin commit + wrap qua 1 adapter [suy luận — `03` §3].
2. deer-flow là chat/workspace product — surface nghiệp vụ của ta (manifest view, verify page, per-tenant outcome list, governance card) vẫn phải thêm ở frontend (additive). **Không có base nào cho ta manifest/verify miễn phí — đó là moat, đúng thiết kế.**
3. Auth-model deer-flow ↔ `X-Api-Key` tenant mapping của ta cần verify trước multi-tenant [suy luận — `03` §71].
4. "Product frontier" mà founder muốn = workbench của deer-flow + governed packs của ta + manifest/verify surface mới — base cho 80% infrastructure maturity, 20% surface phải tự dựng dù chọn ai.

## Đề xuất đường đi

Spike S: fork deer-flow, viết `ewcp_packs` extension (tools → sidecar EWCP API) + 1 skill invoice_recon, chạy end-to-end intent→ask-back→manifest trong workbench của họ — **1 session, kill criteria: không graft được ask-back hoặc file upload mà không sửa upstream**. Nếu spike pass → spec 003: port UI surfaces (manifest/verify/decision inbox) + packs mới. Nếu fail → fallback ii-agent (full-product Apache-2.0) hoặc OpenHands SDK.

## Mở — cần founder chốt

1. Chốt deer-flow làm base + duyệt spike S (1 session)? Hay muốn Dify (product-complete, chấp nhận 1-tenant-1-instance)?
2. Giữ song song repo hiện tại (kernel + packs + governance API = sidecar) — repo base mới là repo riêng chứ extension + custom frontend. Đúng ý anh chứ?
