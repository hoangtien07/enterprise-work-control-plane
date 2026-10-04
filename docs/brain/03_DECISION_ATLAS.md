# 03 — Decision atlas: chốt / hoãn / mở

Ba trạng thái: **FROZEN** (đã quyết trong thesis v1, đổi thì cần ADR +
falsifier kích hoạt), **DEFERRED** (cố tình hoãn — kéo ra bởi điều
kiện/gate, KHÔNG được quyết sớm "cho chắc"), **OPEN** (chưa có chủ hoặc
chưa đủ dữ kiện).

FROZEN tách hai loại (council 2026-10, trap T19): **FROZEN-E** = đóng
băng bởi evidence (có mental-model backing); **FROZEN-A** = đóng băng
bởi authority/design bet — chưa có evidence implementation, phải ghi
điều kiện promote/hạ cấp.

## FROZEN — thesis v1 (`docs/strategy/REBUILD_THESIS_V1.md`)

| Quyết định | Loại | Nội dung | Đổi khi nào |
|---|---|---|---|
| Root entity | **E** | TaskRequest là universal root; TaskMode ∈ {EXPLORATORY, GOVERNED_WORKFLOW, GOVERNED_OUTCOME} | falsifier: domain entity không fit được task frame |
| Evidence tiers | **E** | ExecutionReceipt → EvidenceBundle → VerificationManifest | falsifier từ spike S5/S6 |
| Prevention > proof | **E** | Permission/scope enforce tại L3 gateway, không ở prompt | M6 falsified |
| Performance ≠ authority | **E** | pass^k chỉ tạo AutonomyRecommendation → policy | M5 falsified |
| Verify end-state | **E** | Accept/reject qua state-check, không qua self-report | M7 falsified |
| Layer stack 7 lớp | **A — PROVISIONAL** | L0 intake → L1 registry → L2 kernel → L3 Capability Gateway → L4 ExecutionStrategy → L5 FoundationPort → L6 substrate | promote khi outcome đầu chạy end-to-end M-0.5; falsifier: layer nào chứng minh không cần/sai vị trí |
| Keyed serialization | **A — PROVISIONAL** | Writes serialize per conflict-key, không global mutex | promote cùng M-0.5; falsifier: conflict-key không partition được domain |
| L1 OutcomeRegistry tối thiểu | **A** | build ở M-0.5 (council quyết — `outcome_type` không còn free string) | falsifier: registry thêm friction không lợi khi chỉ 1 outcome |
| Repo strategy | **A** | Lab = evidence archive; product repo `enterprise-work-control-plane` (đã tạo 2026-10-01); tests-first; conformance port cùng adapter đầu tiên tại G4 | falsifier kích hoạt |
| Sequencing | **A** | G1→M0→M0.5→M1→M2→G2→spikes→G3→G4 (G0 WAIVED 2026-10-01) | founder sửa |
| 12 nguyên tắc | **A** | xem thesis §principles — một số là bets (M10 moat, JIT) | beliefs.md tracking |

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
| OpenClaw (hoặc chat-gateway tương đương) làm channel adapter | post-M-1 | ≥1 tenant thật đòi Zalo/chat delivery + S8 pass; KHÔNG bao giờ là product base (council2: trust-model impedance + ClawHub security record) |
| Zalo Bot/OA notify channel | sau S8 | spike S8 verify file round-trip + OA `user_send_file`; file UX V1 = in-app + email |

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
