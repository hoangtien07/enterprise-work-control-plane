# Council review 2026-10 — EWCP (5 reviewers)

Review đa chiều, adversarial theo `docs/brain/00_EPISTEMIC_RULES.md`: mỗi
reviewer được yêu cầu tìm lỗi + falsify, KHÔNG đồng thuận êm. Severity:
critical / major / minor / question.

**Method.** 5 chuyên gia chạy song song (workflow `ewcp-council-v1`), mỗi
người clone repo + đọc `docs/brain/` + corpus trong lab repo, rồi xuất
structured section. Một reviewer (kernel-architect) bị hạ tầng session
chặn — section đó là self-review của orchestrator, được gắn nhãn rõ (bias
đã khai báo; 2/2 critical của nó được invariant-tester verify độc lập bằng
PoC → vẫn giữ).

| Section | Reviewer | Trọng tâm | Kết quả nổi bật |
|---|---|---|---|
| `kernel-architect.md` | orchestrator self-review *(bias flagged)* | kernel design vs thesis | 2 critical bypasses, M-1 ordering |
| `invariant-tester.md` | devin-f4f116d8… | invariants ↔ tests, adversarial PoC + mutation sweep | **12/13 PoC bypass thành công; 5/19 mutants sống sót** |
| `product-strategist.md` | devin-2649e30f… | roadmap M-0→M-2, wedge, don't-build | roadmap đầy đủ + 8 probes runtime |
| `cold-start-auditor.md` | devin-e11618e5… | session mới đọc repo có đủ context không | bản đồ tham chiếu chết + file docs thiếu |
| `epistemic-redteam.md` | devin-9a0d05ac… | chất lượng tri thức của docs/brain | 20 dòng claim→evidence→verdict, 7 traps mới |
| `SYNTHESIS.md` | orchestrator | hợp nhất: convergent defects, bất đồng, quyết định cần founder | — |

**Headline verdict.** Ontology đúng hướng (TaskRequest root, TaskMode dial,
pull-based seam) nhưng enforcement ở M-0 yếu: có ≥3 đường độc lập để một
WorkRun đạt `VERIFIED` mà không cần state-check nào (invariant-tester B1/
B2/B3+B12 — đã verify bằng PoC), và toàn bộ citation trail của brain trỏ
vào nhánh chưa-merge của lab repo (epistemic P0 — đã sửa trong PR này bằng
cách port governance docs + `docs/EVIDENCE_MAP.md`).

**Đã áp dụng trong PR này** (phần docs, không phải code fixes):
port `docs/strategy/` (thesis/beliefs/gates/constraints/rebuttal),
`docs/EVIDENCE_MAP.md`, `docs/strategy/DEVELOPMENT_STRATEGY.md`,
`docs/NEXT.md`, `docs/dev/HOWTO.md`, `docs/adr/` template, sửa `docs/brain/`
theo verdict của epistemic-redteam, CI pytest. Code hardening (F1–F9 trong
SYNTHESIS) được xếp vào M-0.5 — xem `docs/NEXT.md`.
