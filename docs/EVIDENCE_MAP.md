# Evidence map — citation → nơi resolve được

`docs/brain/*` cite nhiều file nằm trong repo cha
`hoangtien07/agent-runtime-lab`. **Tình trạng (2026-10-01):** corpus +
strategy docs nằm trên các nhánh PR **chưa merge** của lab (open PRs
#46–51). Governance docs đã port sang repo này (`docs/strategy/`).
Cho tới khi lab PRs merge, resolve citation theo bảng này — pointer không
resolve được là [unverifiable-pointer] theo trap T17.

Format chuẩn cho citation từ nay: `repo@branch:path`.

## Governance docs — ĐÃ PORT sang repo này

| File | Vị trí trong repo này | Nguồn lab |
|---|---|---|
| REBUILD_THESIS_V1.md | `docs/strategy/REBUILD_THESIS_V1.md` | `agent-runtime-lab@devin/1790782020-rebuild-thesis-v1:docs/strategy/` |
| beliefs.md | `docs/strategy/beliefs.md` | cùng nhánh |
| GATE_CONTRACT_G0_G1.md | `docs/strategy/GATE_CONTRACT_G0_G1.md` | cùng nhánh |
| CONSTRAINT_SHEET.md | `docs/strategy/CONSTRAINT_SHEET.md` | `agent-runtime-lab@devin/1790838240-g0-waived-constraints:docs/strategy/` |
| COUNCIL-REBUTTAL-2026-09.md | `docs/strategy/COUNCIL-REBUTTAL-2026-09.md` | nhánh thesis |

## Corpus digests — CHƯA resolve từ merge-state (chờ Q1)

Số liệu trong `docs/brain/01,02` cite các file này. Hiện chỉ đọc được
trên nhánh của lab, chưa merge vào `dev`/`main`:

| File được cite | Repo@branch:path |
|---|---|
| `design-rationale.md` | `agent-runtime-lab@devin/1790705900-corpus:docs/research/findings-tech/` |
| `agent-loop-internals.md` | cùng nhánh, `findings-tech/` |
| `context-memory-engineering.md` | cùng |
| `single-vs-multiagent.md` | cùng |
| `approval-eval-mechanics.md` | cùng |
| `benchmarks-completion-cost.md` | cùng |
| `durable-execution.md` | cùng |
| `protocols-standards.md` | cùng |
| `enterprise-binding-internals.md` | cùng |
| `failure-analysis.md` | cùng |
| `ms-google-suites.md` | cùng |
| wave-1 digests (~11 file) | `agent-runtime-lab@devin/1790705900-corpus:docs/research/findings/` |
| report tổng hợp | `agent-runtime-lab@devin/1790705900-corpus:docs/research/` |

## Spec/ADR trong lab (default branch `dev` — resolve được)

| File | Repo@branch:path |
|---|---|
| Spec 001 invoice-recon | `agent-runtime-lab@dev:docs/specs/001-mvp0-invoice-recon.md` |
| ADR 0001 executor-kind/LLM_STEP | `agent-runtime-lab@dev:docs/adr/0001-executor-kind-llm-step.md` |
| STRATEGY.md (cũ, đã superseded bởi thesis v1) | `agent-runtime-lab@dev:docs/strategy/STRATEGY.md` |
| conformance harness | `agent-runtime-lab@dev:scripts/run_conformance.py` |
| lab code precedent (`blob_store.py`, `api/app.py`) | `agent-runtime-lab@dev:src/ocp/` |

## Quy tắc duy trì

- Khi lab PRs merge: update bảng này → `@dev:...`, xóa cảnh báo.
- Citation mới trong docs phải dùng format `repo@branch:path` (hoặc
  path nội bộ repo này). Citation không resolve được → gắn nhãn
  `[unverifiable-pointer]` hoặc xóa — KHÔNG để pointer chết (T17).
