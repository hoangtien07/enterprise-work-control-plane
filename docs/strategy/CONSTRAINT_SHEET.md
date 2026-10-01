# CONSTRAINT SHEET — G0 record (2026-10-01)

**Status: G0 WAIVED by founder.** Founder quyết định bỏ qua khảo sát G0 —
"dự án cứ tiếp tục triển khai theo hướng frontier nhưng không lo về thị
trường triển khai". File này ghi lại constraints thực tế được nêu + implicit
assumptions suy ra, để các gate sau vẫn có cái để chấm.

## Constraints founder đã nêu (recorded)

| Trường | Giá trị |
|---|---|
| deployment | **Data lưu tại doanh nghiệp** — on-prem / customer-side residency là điểm mạnh chủ động, không phải option |
| deployment model | **Managed deploy + handover** (2026-10-01): founder deploy hộ vào infra khách, bàn giao sau cấu hình; business data do khách quản lý |
| telemetry | **Correction/Q&A data egress về founder được phép** — có consent flag per tenant + anonymize (flywheel cải thiện chất lượng); business data KHÔNG egress |
| model strategy | **Multi-provider API tối ưu chi phí** — provider-agnostic gateway (LiteLLM-class), routing theo $/outcome |
| market pressure | **Không lo thị trường triển khai** — build theo frontier direction, không optimize GTM ngay |

## Implicit assumptions (ghi nhận, falsify khi sai)

| Giả định | Nếu sai thì |
|---|---|
| runway không phải binding constraint (research-grade build) | khi kinh phí trở thành vấn đề, founder ghi lại sheet này |
| time = founder + agent sessions (không thuê dev) | scale plan đổi |
| distribution = TBD sau khi có artifact chạy được | interviews G1 vẫn cần khi muốn bán |
| interviews không còn là blocker của G1 (market bỏ qua) | customer feedback vẫn là nguồn falsify domain giả định |

## Hệ quả cho gate graph

- G0: **WAIVED** — không còn là blocker.
- G1: giữ exit criteria kỹ thuật (beliefs + spike + ADR); mục "≥5 interviews"
  chuyển thành OPTIONAL/deferred theo "không lo thị trường" — nhưng vẫn được
  khuyến nghị trước khi scope domain cụ thể.
- Repo mới: trigger đổi từ "G1 exit" thành "founder directive 2026-10-01" —
  tạo `enterprise-work-control-plane` ngay, scaffold M-0 theo thesis v1
  (tests-first, conformance harness port trước).
- Scope discipline không còn anchor ngoài → thay bằng: mọi thứ build phải
  qua spike/gate evidence; giữ trap "infra trước quyết định" trong
  `docs/brain/04_TRAPS.md` như cơ chế tự kiểm.
