# 03 — Decision atlas: chốt / hoãn / mở

Ba trạng thái: **FROZEN** (đã quyết trong thesis v1, đổi thì cần ADR +
falsifier kích hoạt), **DEFERRED** (cố tình hoãn — kéo ra bởi điều
kiện/gate, KHÔNG được quyết sớm "cho chắc"), **OPEN** (chưa có chủ hoặc
chưa đủ dữ kiện).

## FROZEN — thesis v1 (`docs/strategy/REBUILD_THESIS_V1.md`)

| Quyết định | Nội dung | Đổi khi nào |
|---|---|---|
| Root entity | TaskRequest là universal root; TaskMode ∈ {EXPLORATORY, GOVERNED_WORKFLOW, GOVERNED_OUTCOME} | falsifier: domain entity không fit được task frame |
| Evidence tiers | ExecutionReceipt → EvidenceBundle → VerificationManifest | falsifier từ spike S5/S6 |
| Layer stack | L0 intake → L1 registry → L2 kernel → L3 Capability Gateway → L4 ExecutionStrategy → L5 FoundationPort → L6 substrate | falsifier: layer nào chứng minh không cần/sai vị trí |
| Prevention > proof | Permission/scope enforce tại L3 gateway, không ở prompt | M6 falsified |
| Performance ≠ authority | pass^k chỉ tạo AutonomyRecommendation → policy | M5 falsified |
| Verify end-state | Accept/reject qua state-check, không qua self-report | M7 falsified |
| Keyed serialization | Writes serialize per conflict-key, không global mutex | falsifier: conflict-key không partition được domain |
| Repo strategy | Lab = evidence archive; product repo mới sau G1, tests-first porting, conformance harness là thứ đầu tiên port | G1 exit |
| Sequencing | Gate graph G0→G1→M0→G2→spikes→G3→G4 | founder sửa |
| 12 nguyên tắc | xem thesis §principles | beliefs.md tracking |

## DEFERRED — pull-based, có điều kiện kích hoạt

| Quyết định | Hoãn đến khi | Trigger kéo ra |
|---|---|---|
| Substrate (LangGraph/Temporal/custom…) | G3 | ≥1 governed outcome chạy end-to-end trên repo mới + constraint rõ (durability, pause/resume, keyed writes) |
| Foundation agent runtime (OpenHands SDK / tự viết / khác) | G4 | có task class thật cần FOUNDATION_AGENT mà WORKFLOW không đủ |
| FoundationPort interface | cùng G4 | ≥1 adapter thật — seam do adapter kéo ra (M9) |
| Capability Gateway chi tiết (schema scope, attenuation) | M-0→G2 | S5 (Odoo governed-write) đo được tập capability tối thiểu |
| VerificationManifest schema v2 | sau S5+S7 | có ≥1 domain validator thật + số liệu judge-vs-deterministic |
| Deployment model (SaaS/self-hosted/hybrid) | sau ≥5 interviews G1 | customer pull — họ muốn dữ liệu nằm đâu |
| Model routing/cost policy | sau S6 | $/verified-outcome trên ≥2 model tiers |
| Multi-agent có dùng không | khi có task parallelizable thật | default: KHÔNG (M4) trừ research fan-out |

## OPEN — cần chủ + dữ kiện để đóng

| Câu hỏi | Chủ | Cần gì để đóng |
|---|---|---|
| ~~G0 constraint sheet~~ | **founder — WAIVED 2026-10-01** | waived; constraints thật ghi trong `CONSTRAINT_SHEET.md` (lab repo) + AGENTS.md repo này |
| Domain đầu tiên sau invoice-recon | founder + interviews | ≥5 interview + kênh phân phối rõ |
| Odoo edition target (Online/sh/on-prem) | founder + khách đầu | interview khách Odoo cụ thể |
| Quyền ghi ERP của agent (đề xuất/draft/post) | từng khách | per-tenant policy — câu hỏi onboarding, không phải global |
| ~~Tên repo mới~~ | **founder — ĐÃ CHỐT** | `hoangtien07/enterprise-work-control-plane`, founder directive 2026-10-01 |
| Beliefs còn confidence thấp (<0.6) | cả hai | xem beliefs.md — mỗi cái có falsifier + spike đính kèm |

## Quy tắc dùng atlas

- Trước khi "quyết định" bất cứ thứ gì: tra bảng — nếu FROZEN thì
  follow, nếu DEFERRED thì **từ chối quyết sớm** (trừ khi trigger đã
  xảy ra — nêu bằng chứng trigger), nếu OPEN thì ghi owner + điều
  kiện đóng.
- Đổi FROZEN: mở ADR, nêu falsifier nào đã kích hoạt.
- Mọi thứ không có trong atlas mà session muốn chốt → đưa vào OPEN
  trước, không quyết lặng.
