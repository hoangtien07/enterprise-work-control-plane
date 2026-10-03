# Competitive Council 2026-10 — EWCP vs frontier products + quyết định repo base

**Câu hỏi của founder:** (1) hướng phát triển phần mềm có cạnh tranh được với frontier prod chưa — OpenAI (Codex/ChatGPT agent), Claude agents, Devin, Genspark, clex AI pháp luật VN, v.v.; (2) tránh over-engineering — frontier xử lý layering như nào; (3) sau PR #17 chọn deer-flow 2.0 làm base — spike S kiểm chứng.

**Method:** 3 expert sessions + 1 spike chạy code thật. Đây là council đầu tiên có **evidence chạy được**, không chỉ desk research.

---

## 0. Verdict tổng hợp

| Agent | Câu hỏi | Verdict |
|---|---|---|
| Frontier stack audit (`01`) | EWCP over-engineer? | **Không ở ý tưởng, có ở hình thức** — 7 layer L0–L6 nặng hơn canonical ~5 thành phần của frontier |
| Competitive map (`02`) | Cạnh tranh được frontier không? | **Thua head-to-head agent tổng quát; thắng ở wedge giao 3 trụ** (sealed evidence × infra-khách × VN packs) |
| Red-team deer-flow (`03`) | Topology "deer-flow base + EWCP sidecar"? | **NO_GO** — đảo ngược layering thesis, moat thành plugin trong release cadence ByteDance |
| Spike S (`04`) | Graft extension có chạy? | **PASS** cả 3 kill criteria — nhưng phát hiện interrupt chỉ model-mediated + bug upstream Gemini adapter |

**Mâu thuẫn trung thực cần founder đọc:** spike chứng minh graft *khả thi kỹ thuật* (PASS) — nhưng red-team chứng minh graft *sai chiến lược* (NO_GO). Hai câu trả lời cho hai câu hỏi khác nhau: "làm được không" ≠ "nên làm không".

---

## 1. Frontier stack audit — "over-engineering" ở đâu (`01-frontier-stack-audit.md`)

10 products audit → mọi frontier hội tụ **~5 thành phần vật lý**:

```
F1 single agent loop → F2 isolated env/task → F3 state = files + append-only transcript
   → F4 policy tại action boundary (middleware/proxy) → F5 domain knowledge = files
```

**Không frontier nào là "service":** approval = knob trong harness; registry = config/files; plan = file trong context (Manus `todo.md`); credential isolation = thin proxy (Claude git proxy), không phải mint service.

**EWCP map:** L0/L2/L4/L5/L6 aligned; ⚠️ cần giữ *không nâng thành service*: OutcomeRegistry (giữ file/config), LLMGateway (giữ in-process client như hiện tại — không ai chạy sidecar), CapabilityGateway (concept đúng, form nên là thin proxy chứ không lease-mint machinery — giữ nội bộ cho tới khi ≥2 consumers).

**Một thứ không ai build: outcome attestation layer.** Manifest = moat của ta — nhưng giữ nó là **sealed artifact kernel phát ra**, không phải service riêng. Quy tắc từ benchmark: *layer chỉ thành module khi ≥2 consumers thật; chỉ thành service khi có deployment boundary thật* — chính xác tinh thần founder yêu cầu.

## 2. Competitive map — thắng/thua trung thực (`02-competitive-map.md`)

**Thua (đừng đánh):** agent tổng quát — ChatGPT Go 132k₫/tháng tại VN, Claude Cowork = "Claude Code cho người không code", Genspark/Manus prompt→deliverable. "Biết tiếng Việt" và "UX non-IT" **không còn là moat**.

**Đối thủ nguy hiểm nhất không phải frontier** — là incumbent VN sở hữu distribution: MISA AVA (free ~30 AI features trong AMIS Kế toán), Bizzi (own JTBD đối soát hóa đơn), akaBot/FPT (Techcombank/VietinBank), M365 Copilot.

**Wedge thật — giao của 3 trụ frontier không làm trong ≤6–12 tháng:**
1. **Sealed evidence** — không frontier nào ship audit-grade attestation (chỉ trace nội bộ).
2. **Deploy trong infra khách** — OpenAI residency chỉ 4 nước châu Á (không VN, chỉ Enterprise); Anthropic inference US-only; Devin bỏ self-hosted 5/2025. ⚠️ *Caveat:* với LLM egress founder đã duyệt, residency wedge còn nửa vời — data-at-rest ở khách, prompt ra ngoài → cần local-model option cho ngành siết cứng (NĐ53/TCCS).
3. **VN domain packs** — hóa đơn TCT/NĐ30/BHXH/VSDC cần dữ liệu thật + SME chấm — không mua nhanh được.

**Đổi câu chữ:** không phải "Devin for business" → **"agent nghiệp vụ có bằng chứng kiểm toán, chạy trong hạ tầng khách, nói đúng nghiệp vụ VN"**. Buyer = người chịu trách nhiệm giải trình. Wedge #1 theo moat: CTCK/securities back-office (VBSE) > invoice-recon (Bizzi đã own — dùng làm validation domain, đúng quyết định hiện tại).

## 3. Quyết định repo base — spike PASS nhưng red-team NO_GO

### Spike S chứng minh được gì (`04-spike-S-evidence.md`)

Extension `ewcp_packs` (1 file `plugin.py` ~300 dòng) đăng ký tool+service+router qua `plugins:` config, **0 dòng sửa upstream** (chỉ 2 file do installer của họ tự ghi). Run thật: tool → POST sidecar `/tasks` → pending_questions → card `human_input` form trong state; model tự gọi `ask_clarification` → interrupt thật. Lệnh tái hiện đầy đủ trong report.

### Nhưng phát hiện 3 gap kiến trúc quan trọng

1. **Wrap middleware observational-only** — extension không chặn được tool call của agent (phải chặn ở tool layer, không ở wrap layer).
2. **Interrupt cứng chỉ model-mediated** — `Command(goto=END)` bị nuốt; dừng thật cần model tự gọi `ask_clarification` (không deterministic).
3. **Bug upstream**: `PatchedChatOpenAI` drop `thought_signature` của Gemini 3.x → mọi tool-call replay 400; workaround = native `ChatGoogleGenerativeAI` (đã verify 2-turn).
4. *(chưa verify)* auth mapping deer-flow user → EWCP `X-Api-Key`, file-upload→tool contract, resume-answer path qua UI.

### Red-team NO_GO — 3 lý do cấu trúc (`03-red-team-deerflow.md`)

1. **Đảo ngược layering thesis:** `REBUILD_THESIS_V1` đặt agent runtime ở L6 *dưới* kernel, pull qua `ExecutionStrategy.FOUNDATION_AGENT` khi workload ép. "deer-flow chủ front-door, governance là sidecar" đặt runtime người khác *trên* moat — governance thành optional plugin trong release cadence ByteDance. Đảo ngược Q13 mà không có evidence mới.
2. **Phần deer-flow bán = phần ta phải cấm:** super-agent = bash+file+web+subagents tự do = ungoverned write paths. Dùng đúng chuẩn governed = bịt chính phần tạo giá trị của nó.
3. **Moat-visible surfaces phải tự viết dù chọn base nào:** xlsx preview, decision inbox, manifest card, verify page, VN i18n — deer-flow có **0/5**. Base chỉ quyết định ta build chúng *trong* Next.js monorepo của người khác hay *trên* API của mình.

### Bảng effort (đơn vị Devin session)

| | (a) deer-flow graft | (b) custom workbench trên API hiện có | (c) ii-agent |
|---|---|---|---|
| Graft/spike | 1 ✅ đã xong | — | ~1.5 |
| Governed surfaces custom (manifest/inbox/xlsx/verify/VN) | 2–2.5 (trong Next.js của họ) | 1.5–2 (SPA/Chainlit trên FastAPI) | 2–2.5 |
| Tenant bridge + deploy | 0.5–1 (4 proc) | ~0 (đã deploy 1 proc) | 0.5–1 |
| Demo hardening | 0.5–1 | 1 | 0.5–1 |
| **Tổng → frontier-feel demo** | **≈4.5–6, variance cao** | **≈3–3.5, variance thấp** | **≈5–7** |

Độ phủ nghiệp vụ (complaint #1 của founder) độc lập hoàn toàn với shell — deer-flow mua 0 pack; packs là EWCP-side mọi phương án.

### Topology đề xuất của red-team (flattest)

```
browser → EWCP FastAPI :8080 (1 proc, 1 source of truth)
   ├─ / → workbench SPA 3-pane (queue+inbox | thread+timeline | artifact+governance)
   ├─ POST /tasks → router LLM capped → kernel    ├─ GET /inbox → pending decisions
   └─ /decisions, /manifest, /evidence, /verify (đã có)
→ kernel → SqliteStore + FileCAS
```

deer-flow nếu cần sau → vai trò **channel/skin gọi EWCP API** (repo riêng, không phải base) — đúng chiều `ExecutionStrategy.FOUNDATION_AGENT`: runtime ở dưới, pull-by-need.

---

## 4. Câu hỏi cho founder (chặn)

**Q19 — repo base:** spike chứng minh graft khả thi, nhưng red-team + benchmark frontier cùng chỉ ra topology ngược thesis và đắt hơn (~4.5–6 vs ~3–3.5 sessions, variance cao hơn) trong khi mọi surface moat vẫn custom. Đề xuất: **bỏ "deer-flow làm base", chuyển sang (b) workbench custom trên API hiện có**; giữ deer-flow như *tham khảo UX* + optional channel sau. Có evidence thay đổi từ spike nhưng chiến lược nghiêng mạnh về (b) — anh chốt?

**Q20 — nếu vẫn muốn agent-shell feel cho investor:** deer-flow ở vai trò skin/channel gọi EWCP API (repo riêng, frontend host EWCP surfaces) — thêm ~1–2 session sau khi workbench xong. Cần không?

## 5. Ghi nhận kỹ thuật (không chặn)

- Extension `ewcp_packs` + stub + lệnh tái hiện nằm trong `04-spike-S-evidence.md` — reusable nếu sau này chọn channel path.
- Bug `thought_signature` upstream deer-flow: ứng viên 1 PR nhỏ upstream (tốt cho quan hệ + giảm diverge nếu adopt skin path).
- Frontier flat list (§3 report 01) → đưa vào `DEPENDENCY_STRATEGY.md` như anti-pattern checklist khi review PR sau này.
