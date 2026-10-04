# Frontier Gates 2026-10 — frontier giải quyết các gate chặn như nào

**Câu hỏi founder:** tham khảo cách frontier giải quyết các gate chặn — map vào các quyết định đang treo của EWCP (Q22–Q25 + 3 kill conditions từ workspace council).

**Method:** 4 expert sessions. Reports: `01` HITL/approval gates (10+ products), `02` done/verified gates (draft-vs-sealed trust tiers), `03` launch/scope/kill gates (postmortems + shipping criteria), `04` precedent map thẳng vào Q22–Q25.

---

## 0. Verdict tổng hợp

| Gate | Frontier làm gì | EWCP đứng đâu |
|---|---|---|
| **HITL/approval** (`01`) | Hội tụ 4 lớp: mode baseline → deny>ask>allow rules → classifier judgment → OS sandbox; consumer agents gate theo irreversibility (watch mode, takeover) | **Đã vượt frontier** ở grant scoping (lease per-workrun vs per-session) và decision shape (5 options vs binary). Thiếu 4 thứ (§1) |
| **Done/verified** (`02`) | **Không ai ship two-tier trust model** — consensus: done=self-report, trust=provenance (citations/logs/replay); gate thật nằm NGOÀI agent (CI+human, monitor-model) | VerificationManifest + /verify = moat được evidence xác nhận là trống trên toàn OSS/frontier |
| **Launch/kill** (`03`) | Gate **evidence-shaped** không calendar: query-mix giết Operator, engagement giết Meta bots/Google+, own-eval của Harvey. Kill default = merge capability, không xóa | 3 kill conditions của ta đúng hướng; cần định danh metric + 3 cơ chế thiếu (§3) |
| **Q22–Q25** (`04`) | Enterprise-depth-first thắng (Hebbia profitable, Harvey $100M, Veeva, Datadog, Glean); prosumer-first trả giá (Jasper, Tome, Airtable layoffs) | Trả lời trực tiếp — §4 |

## 1. Gate HITL — EWCP thiếu 4 thứ frontier có (report `01`)

1. **Risk-tiered decision card**: action + diff/evidence + blast radius + why-flagged + risk tier; thêm option `approve_with_narrowed_scope`.
2. **Escalate-when-unsure**: confidence/topic trigger → AWAITING_* (frontier classifier layer).
3. **Takeover primitive**: approver tự làm bước sensitive (credential, ký, xác nhận ngân hàng), segment ghi vào manifest là `human_executed`.
4. **Role-bound approver + optional quorum** cho money/regulated classes — không first-to-respond.

**Trap số 1 phải tránh**: "always allow" rule accumulation (Claude Code `settings.local.json`) — với regulated wedge nó bào mòn governance âm thầm. EWCP giữ lease-only grants; pattern lặp → promote thành versioned `AutonomyRecommendation` qua admin. Silence = deny; AWAITING_* timeout→reject + re-route.

## 2. Gate done/verified — moat được xác nhận, cộng 1 cảnh báo (report `02`)

- **Confirmed:** không frontier nào cho bên thứ ba re-run checks trên sealed inputs. Manus replay/Devin recording = process transparency; Perplexity citations = provenance. Verification-as-contract vẫn là whitespace → moat `VerificationManifest` + `/verify` đứng vững.
- **Cảnh báo Perplexity:** provenance ≠ verification (1/6 citations không support claim; 18% click-through). Badge **UNVERIFIED** trên EXPLORATORY artifacts phải dominate mọi citation chrome — không thì user đọc citation như verification, lặp đúng bẫy Perplexity.
- **Copy patterns:** Copilot draft→PR + CI gate (artifact chỉ "done" khi check ngoài pass); Sierra/Decagon monitor-model (QA scoring ngoài self-report); Codex "explicitly communicate failed check" — failure semantics cứng: gate fail giữ DRAFT + nói rõ check nào fail, không silent-retry.

## 3. Gate launch/kill — adopt 3 cơ chế frontier (report `03`)

3 kill conditions của ta **đúng hướng** nhưng cần siết:

1. **Usage-evidence làm kill-signal chính** — metric định danh: % manifest được buyer mở/action, correction-submit rate trên doc thật. (Operator/Meta bots/Google+ đều chết vì engagement-on-artifact.)
2. **Launch eval threshold (ASL-style) + staged ladder** — validator bắt ≥X% seeded-error trên corpus thật anonymized TRƯỚC khi buyer chạm artifact; lộ trình concierge→design-partner→pilot→self-serve, mỗi bước ghi evidence-to-advance. Đây là gate EWCP đang thiếu hoàn toàn — và quan trọng gấp đôi với buyer regulated (Harvey thắng bằng trust).
3. **Kill-merge default + postmortem 1 trang** — studio chết → validators/parsers/correction-data merge về wedge platform (không xóa); postmortem ghi metric đã bắn. Mỗi lần kill = tích lũy moat.
4. **Dogfood-as-precondition** (thêm từ frontier): không artifact nào ra design partner nếu chưa chạy trên doc thật trong chuỗi nội bộ.

**Hiệu chỉnh commoditization trigger:** nửa đầu đã fire (ChatGPT Work/Cowork/Genspark ship per-task deliverables); trigger đúng = khi horizontal ship *verified* workspace (state-check + evidence trail) — phần đó chưa ai ship.

## 4. Trả lời trực tiếp Q22–Q25 (report `04`, Ma trận quyết định)

| Q | Frontier precedent | Recommendation | Confidence |
|---|---|---|---|
| **Q22** Studio shape | Hebbia Matrix ($13M→~$48M profitable, 1 surface đúc-domain); Harvey Review Tables ($100M ARR, per-cell verify) vs Canva/Genspark general = prosumer | **Đúc theo outcome pack** — "rows=chứng từ, cols=checks"; manifest card = hero | Cao |
| **Q23** Thứ tự | Veeva (CRM wedge→Vault moat 3 năm sau→$3.2B); Harvey (Vault/Review khi đã ~$50M); Datadog 6 năm 1 product | **Giữ thứ tự founder** — nhưng "polish" = **validator depth + data thật + error-recovery**, không phải chrome | Cao |
| **Q24** Exploratory lane | ChatGPT agent = unverified-only; Palantir/Copilot/Harvey ship CẢ 2 lanes, boundary ở consequence layer; Stanford: RAG closed-corpus vẫn hallucinate 17-33% | **Lane KHÔNG bắt buộc cho demo** → PA-B verified-only hợp lệ; nếu PA-A thì firewall ở action layer, không chỉ nhãn | Trung-cao |
| **Q25** Prosumer defer | Enterprise-first thắng: Harvey/Glean $100M<3yr, Hebbia profitable, Veeva; prosumer-first trả giá: Airtable 40% layoffs, Jasper collapse, Tome pivot | **Defer, enterprise-first**; "free effort" = self-serve deploy tồn tại + pull evidence | Cao |

**Kill conditions audit:** KC-1 commoditization = precedent mạnh nhất (Jasper/Tome/Chegg wrapper-kills, trigger cụ thể = MISA AVA bundle đối-soát + VN residency). KC-2 persona = giữ (kill-the-ICP không kill-product). KC-3 velocity = **không có frontier precedent** (Harvey nhanh, Hebbia chậm, Palantir rất chậm — đều sống) → đổi thành **learning-velocity gate**: DP conversations + verified outcomes + falsifiers/tháng, mục đích chặn zombie-effort chứ không ép ship-date.

## 5. Hành động đề xuất (sau khi founder chốt)

1. Ghi 3 cơ chế frontier (usage-metric kill-signal, seeded-error launch threshold, kill-merge+postmortem) vào DECISIONS + NEXT.md.
2. Decision card nâng cấp (risk tier + narrowed-scope option) — spec khi build studio đối soát.
3. Q22–Q25: frontier evidence nghiêng rõ — studio đúc-domain, giữ thứ tự đối soát→dossier (polish = validator depth), demo verified-only (→ PA-B), defer prosumer. Founder chỉ cần confirm hoặc nêu falsifier.

**Câu hỏi duy nhất thật sự mở sau council này:** Q24/PA-A — nếu founder vẫn muốn lane exploratory trong demo vì lý do investor story, frontier (Palantir/Copilot) chỉ đư��ng làm đúng: firewall ở action layer + nhãn UNVERIFIED dominate, không phải chỉ nhãn.
