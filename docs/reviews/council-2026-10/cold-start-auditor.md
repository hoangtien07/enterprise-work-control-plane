<!--
Council EWCP 2026-10 — section: cold-start-auditor
Tác giả: child session devin-e11618e5603d4d768ee55d9269f8f286 (workflow ewcp-council-v1, chạy độc lập)
Structured output verbatim.
-->

# Cold-Start Audit — Docs/Context (slug: cold-start-auditor)

**Verdict:** Docs/brain viết tốt, tự giải thích được *tư duy* của project — nhưng một
session mới **không thể tuân thủ epistemic rule #1 của chính repo** ("cite nguồn cụ thể"),
vì toàn bộ nguồn được cite nằm ngoài repo này, trên **4 nhánh chưa-merge** của lab repo
`hoangtien07/agent-runtime-lab`. Default branch của lab (`origin/HEAD -> dev`, tip
`29c9f8e`) không chứa `docs/research/`, `docs/brain/`, `docs/strategy/REBUILD_THESIS_V1.md`,
`beliefs.md`, `CONSTRAINT_SHEET.md`, hay `GATE_CONTRACT*`. Claim "lab repo giờ là evidence
archive" (`AGENTS.md:4-5`, `README.md:8-10`, `03_DECISION_ATLAS.md:19`) **bị falsify với
người đọc ở default branch**: archive tồn tại nhưng không đọc được nếu không biết tên nhánh.

## Phương pháp

- Đóng vai session mới: đọc đúng thứ tự `AGENTS.md` → `README.md` → `docs/brain/*` →
  `conformance/README.md` → `src/` → `tests/` → `pyproject.toml`.
- Chạy `.venv/bin/python -m pytest -q` → **20 passed** (đã verify trên máy).
- Verify mọi tham chiếu chết bằng `git ls-tree` trên tất cả nhánh remote của lab repo.

## Bản đồ tham chiếu chết (đã verify bằng git)

| Tham chiếu trong repo này | Trạng thái thực tế |
|---|---|
| `docs/research/` + ~11 digest file (`design-rationale.md`, `agent-loop-internals.md`, `context-memory-engineering.md`, `single-vs-multiagent.md`, `approval-eval-mechanics.md`, `benchmarks-completion-cost.md`, `durable-execution.md`, `protocols-standards.md`, `enterprise-binding-internals.md`, `failure-analysis.md`, `ms-google-suites.md`) — cite ở `00:12`, `01:4-5` và ~20 chỗ `[*.md]` inline trong 01/02 | **Chỉ tồn tại** trên nhánh `devin/1790705900-corpus` (tip `dca3ddb`) của lab — 22 file, không merge vào `dev`/`main` |
| `docs/strategy/REBUILD_THESIS_V1.md` — cite ở `README.md:8`, `03:8`, `05:3-4`, commit message, docstring `models.py:1` | Chỉ trên `devin/1790782020-rebuild-thesis-v1` (kèm `COUNCIL-REBUTTAL-2026-09.md`, `GATE_CONTRACT_G0_G1.md`, `beliefs.md`) |
| `beliefs.md` — write-target bắt buộc ở `00:21-22`, `00:52-53`, `02:5-6`, `03:45`, `brain/README:39` | Không có trong repo này; chỉ trên nhánh thesis của lab (`docs/strategy/beliefs.md`) |
| `CONSTRAINT_SHEET.md` — cite ở `03:40` | Chỉ trên `devin/1790838240-g0-waived-constraints` |
| `GATE_CONTRACT` (G0 sheet) — cite ở `02` M13 | Chỉ trên nhánh thesis (`docs/strategy/GATE_CONTRACT_G0_G1.md`) |
| `docs/adr/` — cite ở `brain/README:14` | Không tồn tại trong repo; lab `dev` có `docs/adr/0001-executor-kind-llm-step.md` (precedent format) |
| `scripts/run_conformance.py` — `AGENTS.md:67`, `conformance/README.md:8` | Có trong lab `dev` — hợp lệ vì đánh dấu DEFERRED rõ ràng |
| Spike S5/S6/S7 — cite ở `01:58`, `02` M16, `03:30-31` | **Không có spec ở đâu cả** (cả trên các nhánh) — chỉ là tên |

## Cold-start audit table

| # | Step session mới làm | Stuck point | Fix đề xuất |
|---|---|---|---|
| 1 | Đọc `AGENTS.md` | Dòng 4-5 trỏ "docs/strategy/ của repo cha" — phải tự clone repo thứ 2; và khi clone xong (nhánh `dev`) **vẫn không thấy** strategy docs vì chúng ở nhánh khác | Ghi rõ repo+branch+path trong AGENTS.md; tốt hơn: port file sang (xem danh sách thiếu) |
| 2 | Đọc `README.md` | OK — 7-layer arch + dev commands rõ; "REBUILD_THESIS_V1" là link chết về mặt thực tế | Port thesis hoặc chú thích vị trí nhánh |
| 3 | `docs/brain/README.md` | Tự mô tả là lớp giữa `docs/research/` và `docs/strategy/`+`docs/adr/` — **cả 3 thư mục không tồn tại** trong repo; `brain/README:39` bảo "update docs/strategy/beliefs.md" — không có chỗ để update | Thêm note "corpus/strategy hiện ở lab branch X" hoặc port |
| 4 | `00_EPISTEMIC_RULES.md` | Rule rõ, nhưng 2 nghĩa vụ không thực hiện được: cite `docs/research/` (không có) và ghi `beliefs.md` (không có file, không path, không schema) | Tạo `beliefs.md` stub + schema; evidence map |
| 5 | `01_INDUSTRY_MAP.md` | Mọi số liệu (Chroma 300-token, NoLiMa 11/13, τ-bench pass^k 69→46, Google 180-config, Terminal-Bench $7-29) **không verify được trong repo** — cite `[*.md]` đều trỏ corpus branch | Port digests hoặc `docs/EVIDENCE_MAP.md` trỏ repo+branch+path |
| 6 | `02_MENTAL_MODELS.md` | Models tự giải thích tốt; nhưng evidence cites chết (như trên) + tham chiếu lịch sử không giải thích: FT9→v3.3, "founder rebuttal §16", "founder correction #17/#19", "FT 98:0" | Có thể chấp nhận nếu evidence map tồn tại; nếu không thì số liệu = unverifiable claims |
| 7 | `03_DECISION_ATLAS.md` | Doc hữu ích nhất; nhưng FROZEN cite `thesis v1` (chết), "12 nguyên tắc §principles" (chết), và **gate graph G0→G1→M0→G2→spikes→G3→G4 không có định nghĩa exit criteria** trong repo → rule "DEFERRED thì từ chối quyết sớm trừ khi trigger xảy ra" không đánh giá được | Port `GATE_CONTRACT_G0_G1.md` + viết def G2–G4 + spec S5/S6/S7 |
| 8 | `04_TRAPS.md` | **OK — self-contained** | — |
| 9 | `05_GLOSSARY.md` | "Thesis là nguồn chuẩn" (chết); thiếu term dùng xuyên docs: gate, G0–G4, spike, wedge, council, FT, registry | Port §principles hoặc inline def; bổ sung term |
| 10 | `conformance/README.md` | Honest placeholder, đúng tinh thần DEFERRED | Thêm path cụ thể `agent-runtime-lab@dev:scripts/run_conformance.py` |
| 11 | Đọc `src/` | Code nhỏ, docstring tốt; nhưng L1 Registry trong arch không có module/spec → "thêm outcome type" không có đường (hiện `outcome_type` là free string, `models.py:38`) | Ghi posture registry vào atlas DEFERRED + schema tạm |
| 12 | Đọc `tests/` | Đọc được, là tài liệu conventions tốt; `test_evidence_run.py:31` có dead line `run = engine.run.__self__  # noop` | Xóa dòng |
| 13 | Môi trường/dev loop | `pyproject.toml` đủ cho M-0 (deps `[]`, dev=pytest); **không CI** (không `.github/`), không lint config (không ruff/mypy) → "check trước PR" chỉ self-enforced | CI pytest; chốt ruff sau |
| 14 | "Bắt đầu code từ đâu?" | Không có doc "M-0 còn thiếu gì / việc tiếp theo" — gate graph cho sequencing nhưng work item hiện tại không liệt kê ở đâu | Mục "remaining work" trong README hoặc `docs/NEXT.md` |

## Checklist "session mới contribute ngay được không"

| Câu hỏi | Trả lời | Căn cứ |
|---|---|---|
| Biết chạy test? | **Có** | `README.md:32-33`, `AGENTS.md:66`; verify 20 pass |
| Biết thêm 1 deterministic step? | **Một nửa** | `Step` protocol đọc được trong `runtime/deterministic.py:18-24`, nhưng không doc nào nói cách compose/register steps vào executor |
| Biết thêm 1 outcome type? | **Không** | L1 Registry chỉ là ô trong sơ đồ (`README.md:16`); không module, không spec, không biết deferred hay phải build |
| Biết quy tắc evidence/label? | **Có** — nhưng không làm được | `00` rõ ràng; sources và `beliefs.md` không tồn tại trong repo |
| Biết cái gì DEFERRED không được build sớm? | **Có — điểm mạnh nhất** | `03` DEFERRED table rất rõ; trừ việc trigger không đánh giá được (gates/spikes thiếu def) |
| Biết mở PR? | **Một nửa** | Branch `devin/<ts>-<slug>`, base `main`, 1-concern, pytest check (`AGENTS.md:62-67`); thiếu CI, PR template, ADR format |

## File docs còn THIẾU theo độ ưu tiên

| Ưu tiên | File | Nội dung cần có | Ai viết |
|---|---|---|---|
| P0 | `docs/strategy/REBUILD_THESIS_V1.md` | Port nguyên văn từ lab `devin/1790782020-rebuild-thesis-v1` (root governance doc mà mọi FROZEN row cite) | Founder quyết port-nguyên hay chưng cất; agent port được |
| P0 | `docs/strategy/beliefs.md` | Stub + schema: belief / confidence / falsifier / decisions-depending / status; seed từ lab branch | Agent draft, founder duyệt seed |
| P0 | `docs/strategy/GATE_CONTRACT_G0_G1.md` + def G2–G4 | Exit criteria từng gate; trigger rõ cho DEFERRED rows | Port G0/G1; founder viết G2–G4 |
| P0 | `docs/EVIDENCE_MAP.md` | Bảng: tên file cite trong docs/brain → (repo, branch, path). Đến khi corpus merge, đây là cách duy nhất rule #1 enforce được | Agent (mechanical) |
| P1 | Spec spike S5/S6/S7 (`docs/spikes/` hoặc section trong atlas) | Mỗi spike: câu hỏi, artifact bắt buộc, falsifier nó đo, gate nó mở | Founder + council |
| P1 | Posture L1 Registry (trong `03` DEFERRED) | outcome_type hiện free string; registry build khi trigger gì; schema tạm = key + validators + capability schemas | Founder quyết trigger |
| P1 | "Remaining work" doc (`docs/NEXT.md` hoặc README section) | Work items M-0 hiện tại + ai quyết ưu tiên — để session mới có chỗ bắt đầu | Founder |
| P2 | `CONTRIBUTING.md` hoặc `docs/dev/HOWTO.md` | Add Step / add Executor + register strategy / viết StateCheck validator (kèm mutation test rule `AGENTS.md:74`) / PR flow | Agent draft |
| P2 | `docs/adr/README.md` + template | Format cho 4 loại thay đổi cần ADR (`AGENTS.md:48-50`); precedent: lab `docs/adr/0001-executor-kind-llm-step.md` | Founder chọn format |
| P2 | `.github/workflows/ci.yml` | Chạy pytest — hiện "check trước PR" không có gì enforce | Agent |
| P3 | `.env.example` | Chưa cần (M-0 không dùng env var); thêm khi LLM_STEP bị pull — key qua env, không commit sớm | Agent, khi cần |
| P3 | `.python-version` / pin trong pyproject | `requires-python>=3.11` đủ dùng; pin giúp deterministic giữa sessions | Nice-to-have |

## Các hướng tấn công đã thử (và kết quả)

- **Falsify claim "lab = evidence archive"**: falsified cho default-branch reader — corpus chỉ
  trên nhánh `devin/1790705900-corpus`; không doc nào trong repo ghi tên nhánh.
- **Resolve mọi citation `[*.md]` trong 01/02**: 11/11 không có trong repo; 11/11 có trên
  corpus branch của lab (verify bằng `git ls-tree`).
- **Tìm def của gate G0–G4, spike S5–S7**: không có trong repo; G0/G1 chỉ trên nhánh thesis;
  G2–G4 và S5–S7 không có spec ở đâu (kể cả nhánh).
- **Build/test từ hướng dẫn**: pass — `.venv/bin/python -m pytest -q` → 20/20.
- **Tìm đường "thêm outcome type"**: không có — outcome_type free string, registry là ô
  arch chưa build, không doc nói deferred.
- **Cố gắng ghi belief falsified** (vai session mới): không có file/format/path → rule
  không thực thi được.
