# Enterprise Work Control Plane (EWCP)

Execution agent cho công việc doanh nghiệp — "Devin for business": người
dùng thường/team/doanh nghiệp giao task, agent thực thi với governed
outcomes đo được. Khác biệt chủ động: **dữ liệu lưu tại doanh nghiệp**
(on-prem/customer-side) + **multi-provider LLM tối ưu $/outcome**.

Rebuild sạch theo `docs/strategy/REBUILD_THESIS_V1.md` (trong repo này) —
repo cha
[`agent-runtime-lab`](https://github.com/hoangtien07/agent-runtime-lab) giờ
là evidence archive (research corpus ~900 nguồn — citation trail:
`docs/EVIDENCE_MAP.md`).

**Chiến lược dev hiện hành**: `docs/strategy/DEVELOPMENT_STRATEGY.md` —
roadmap M-0.5 → M-2, gates, spike specs, don't-build (output của council
review 2026-10: `docs/reviews/council-2026-10/`). Work queue: `docs/NEXT.md`.

## Architecture (thesis v1, 7 lớp)

```
L0 Task Intake → TaskRequest (universal root) + TaskMode
L1 Registry    → outcome types, validators, capability schemas
L2 Kernel      → WorkRun/Attempt/Deliverable, evidence tiers, policy
L3 Capability Gateway → prevention>proof: scope/permission enforce tại data-flow
L4 ExecutionStrategy  → DETERMINISTIC | LLM_STEP | WORKFLOW | FOUNDATION_AGENT
L5 FoundationPort     → chỉ tồn tại khi có FOUNDATION_AGENT thật (pulled)
L6 Substrate          → runtime/DE engine — chọn tại gate, không trước
```

M-0 hiện tại: kernel ontology + ExecutionStrategy seam + CapabilityGateway
+ evidence tiers + deterministic executor — tests-first, chưa có substrate
và chưa có FOUNDATION_AGENT (đúng thiết kế: adapter được kéo ra bởi
implementation thật ở gate G4).

## Dev

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

Rules: `AGENTS.md` — đọc `docs/brain/` trước mọi quyết định; epistemic
rules bắt buộc (cite hoặc gắn nhãn).
