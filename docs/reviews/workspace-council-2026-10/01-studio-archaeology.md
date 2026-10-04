# Studio Archaeology — Cách các sản phẩm frontier tổ chức "studio" cho non-IT users

Mục tiêu: mổ xẻ cấu trúc workspace/studio của các sản phẩm thật để rút ra taxonomy, pattern "chat → studio spawn", và bảng đối soát engineering weight cho artifacts nghiệp vụ của EWCP (bảng đối soát, hồ sơ chứng từ, manifest card).

Quy ước nhãn: URL = nguồn đã kiểm chứng; [vendor claim] = khẳng định marketing của vendor; [suy luận] = suy luận của tác giả từ evidence gián tiếp.

---

## 1. Mổ xẻ từng sản phẩm

### 1.1 Canva — Magic Studio bên trong editor thật

**(a) Studio là gì.** Canva có 2 lớp rõ rệt: lớp *spawn* là Canva AI (chat/prompt box trên homepage hoặc side-nav trong editor) trả về tối đa 8 template gợi ý; lớp *studio* là full design editor — page canvas, layers, elements panel, timeline cho video. Magic Design không sinh thiết kế "pixel tự do" mà sinh *template drafts* từ nội dung user cung cấp, rồi user bấm "Customize this template" để vào editor thật. [https://www.canva.com/help/using-magic-design/] [https://www.canva.com/help/use-magic-design/]

Artifact lifecycle: prompt/upload → template draft → editable design document (pages, elements, brand kit) → export PNG/PDF/PPTX/video hoặc publish. Agent output trở thành editable artifact bằng cách *điền vào hệ object model sẵn có của editor* — AI không sinh ra một định dạng mới, nó instantiate template trong document model của Canva. [suy luận từ cấu trúc "template + customize"]

**(b) Boundary.** Chat chỉ seed draft + gợi ý; mọi thao tác precision (drag, resize, layer order, animation, brand) nằm trong editor. Chat không phải workspace — nó là spawner.

**(c) Workspace feel.** Studio là source of truth tuyệt đối; AI là một panel trong studio (Canva AI trên side nav). Đây là mẫu "studio-primary": chat hoàn toàn có thể biến mất mà workspace vẫn đứng.

**(d) Engineering signals.** Custom rendering engine (canvas 2D/WebGL), video timeline, asset pipeline, real-time collab — rất nặng, hàng chục năm-engineer tích lũy. [suy luận]

### 1.2 Genspark — một workspace, nhiều suite, mỗi suite một studio

**(a) Studio là gì.** Workspace 6.0 gồm 4 lớp: SecondBrain (memory), Super Agent (intelligence), 3 suite nơi "work gets done" — Build (Design, Code, AgentBase), Office (Slides, Sheets, Docs, GenMail), Content (Chat, Image, Video, Music) — và GenTeam (collab). [https://www.genspark.ai/blog/genspark-ai-workspace-6] Mỗi suite là một studio riêng: AI Sheets là "cell-native interface" — mọi cell editable, formulas/sort/filter như sheet thường, export .xlsx; agent điền thẳng vào cells, có thể "hand off into a connected agent" (sheet → slides). [https://www.genspark.ai/helpcenter/ai-sheets] [https://www.genspark.ai/tools/ai-spreadsheet-generator]

Artifact lifecycle: prompt → agent plan+execute trong sandbox đám mây (browser, filesystem riêng) → artifact mở trong suite editor tương ứng → edit trực tiếp hoặc follow-up prompt → export/share. [https://www.genspark.ai/helpcenter/super-agent]

**(b) Boundary.** Prompt box = cửa ngõ duy nhất; sau khi artifact sinh ra, user sống trong suite editor. Chat quay lại khi cần revise.

**(c) Workspace feel.** "One workspace" = artifact ở nhiều loại share chung context/memory, chuyển giao được cho nhau — chứ không phải một studio đa năng. Đây là mô hình gần nhất với điều founder EWCP muốn: chat front-door, mỗi domain một studio. [vendor claim: "One workspace. All of it."]

**(d) Engineering signals.** Phải build spreadsheet engine, slide editor, doc editor ở fidelity "như thật" — nặng. Moat của họ là orchestration (Mixture-of-Agents [vendor claim]) chứ không phải surface novelty.

### 1.3 Google Flow — studio = grid assets + scene sequencer

**(a) Studio là gì.** Project chứa clips (grid), asset library ("ingredients" — nhân vật/cảnh tạo bằng Imagen hoặc frame save từ clip), camera controls, và **Scenebuilder**: sắp xếp clip thành sequence, drag reorder, trim bằng handles, preview cả sequence, download scene. Edit một clip = chọn đoạn ≤10s + text prompt mô tả thay đổi, tối đa 3 conversational turns giữ context; version cũ save vào project. [https://support.google.com/flow/answer/16935718] [https://blog.google/innovation-and-ai/products/google-flow-veo-ai-filmmaking-tool/]

Artifact lifecycle: prompt/ingredients → clip → save frame làm ingredient → edit có bản version → add to Scene → sequence → export.

**(b) Boundary.** Prompt sinh *material* (clip); studio làm *continuity* (ingredient reuse, extend, camera) và *composition* (sequence). Chat/prompt thao tác ở cấp clip; timeline thao tác ở cấp film.

**(c) Workspace feel.** Cảm giác workspace đến từ *asset persistence*: ingredients, frames, versions, prompts đều là objects tái sử dụng được (Flow TV còn cho xem prompt của clip người khác). Không phải "chat + preview" vì artifact có lifecycle riêng.

**(d) Engineering signals.** UI thực chất nhẹ: clip grid + sequence bar + player. Phần nặng ở model sinh video và giữ consistency giữa clips — không phải surface tech. Bài học: "studio" không nhất thiết là editor phức tạp; một *asset graph + sequencer* đơn giản đã đủ. [suy luận]

### 1.4 OpenAI Canvas — artifact pane cạnh chat, targeted edits

**(a) Studio là gì.** Panel editor mở cạnh chat khi output >10 dòng hoặc khi user nói "use canvas". Trong canvas: user edit text/code trực tiếp; highlight một đoạn → nhập instruction riêng cho đoạn đó; shortcut menu (suggest edits, adjust length, reading level, polish; code: review, add logs, comments, port, fix); nút back khôi phục version trước. [https://help.openai.com/en/articles/9930697-what-is-the-canvas-feature-in-chatgpt] [https://openai.com/index/introducing-canvas/]

**(b) Boundary.** Chat = intent toàn cục + lệnh scope-theo-selection; canvas = document là source of truth. "You control the project in canvas" — user có thể sửa mà không qua chat.

**(c) Workspace feel.** Nửa đường giữa "chat with preview" và workspace: artifact editable + versioned nhưng *chưa* có library/library-level persistence mạnh như Claude Artifacts tab, chưa có multi-artifact. [suy luận]

**(d) Engineering signals.** Rich-text/code editor + inline-diff/suggestion UX + version snapshots. Surface commodity (ProseMirror/Monaco); phần non-trivial là *selection-scoped edit protocol* — map "đoạn highlight + instruction" → surgical edit giữ nguyên phần còn lại. Trung bình.

### 1.5 Claude Artifacts + Cowork — artifact là object hạng nhất, có library

**(a) Studio là gì.** Artifacts mở cạnh chat; có "Artifacts" tab = persistent library (tìm lại, start từ template, organize). Hệ mới (post Aug-2026): saved to account, share trong org, mở trên web, version history compare/restore. Template artifacts = editor thật: "edit a slide, move elements on a design canvas" — Claude Design/Slides/Docs (beta) có canvas editor riêng, export Word/PDF/PPTX/Google Docs. [https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them] [https://support.claude.com/en/articles/9487310-what-are-artifacts-and-how-do-i-use-them] [https://claude.com/features/artifacts]

Cowork: agent mode trên files/folders thật — cloud session, desktop app bridge, browser tích hợp; artifacts trong Cowork saved vào Artifacts view, một số loại "pulls fresh data from your connected apps each time you open it" — artifact là *live view trên data*, không chỉ document tĩnh. [https://claude.com/product/cowork] [https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork] [https://support.claude.com/en/articles/14729249-use-artifacts-in-claude-cowork] Ngoài ra Claude tạo/edit file office thật (xlsx/pptx/docx/pdf) bằng code execution. [https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude]

**(b) Boundary.** Chat = yêu cầu + "Edit with Claude" trên đoạn highlight; artifact = render + direct edit (template artifacts) + version + share. Cowork đẩy boundary xa hơn: studio là filesystem/tools của user.

**(c) Workspace feel.** Mạnh nhất nhóm preview-pane vì artifact *sống ngoài conversation*: library, share link, version tree, data-connected refresh. Đây chính là bậc "artifact becomes durable resource".

**(d) Engineering signals.** Sandboxed renderer (iframe HTML/React/SVG/Mermaid) + version store + per-type editors cho template artifacts + connector plumbing. Medium; phần khó là editors cho slides/design và data-binding.

### 1.6 Manus — "Manus's Computer": studio là máy của agent, user take over được

**(a) Studio là gì.** Mỗi task spin một cloud Linux VM (browser, terminal, editor, filesystem) hiển thị như side pane — user *nhìn agent làm việc* realtime, có thể take over điều khiển browser/VS Code khi agent kẹt (captcha, cần credential). Output cuối = artifact hoàn chỉnh: dashboard, hosted app, document. [https://help.manus.im/en/articles/11711218-how-can-i-take-over-manus-browser-or-vs-code] [https://agents.chainofthought.xyz/p/the-watt-moment-manus-ai-and-the-rise-of-general-purpose-agents] Desktop "My Computer" đưa pattern này xuống máy local. [https://www.digitaltrends.com/computing/meta-brings-manus-ai-agent-to-your-windows-pc-and-mac-for-automating-tasks/]

**(b) Boundary.** Chat = task + approval; studio pane = *observability + intervention surface*, không phải editor. User không edit artifact trong pane — user điều khiển môi trường sinh ra artifact.

**(c) Workspace feel.** Cảm giác "complete" đến từ *transparency + handoff*: artifact được dựng trên máy thật, đường đi mỗi file nhìn thấy được — trust surface chứ không phải editing surface.

**(d) Engineering signals.** Cloud sandbox + screen streaming + input handoff + artifact hosting/deploy. Nặng về infra; UI pane tự nó đơn giản. [suy luận]

### 1.7 Hebbia Matrix — grid-review: hàng = tài liệu, cột = câu hỏi

**(a) Studio là gì.** Spreadsheet-like interface chạy LLM ở scale trên corpus lớn: mỗi row = document/entity, mỗi column = question, mỗi cell = answer kèm citation truy vết về source; Matrix Agent = copilot hỏi trực tiếp trên grid; decomposition của task hiển thị ra thành steps user nhìn/edit/correct được — "decision making processes visual, breaking out internal decisions into a familiar data grid". [https://www.hebbia.com/blog/introducing-matrix-the-interface-to-agi] [https://www.hebbia.com/blog/divide-and-conquer-hebbias-multi-agent-redesign] [https://www.hebbia.com/product]

**(b) Boundary.** Prompt/copilot định nghĩa cột và workflow; grid là nơi *verify + work*: user edit cell, rerun cột, truy citation. Chat không thể biểu diễn "1000 documents × 20 questions" — grid có thể.

**(c) Workspace feel.** Cực mạnh cho dân phân tích vì *mỗi cell là một claim có bằng chứng* — artifact = bảng auditable, không phải prose.

**(d) Engineering signals.** Virtualized data grid + per-cell async job orchestration + citation overlay + ingest pipeline. Surface medium (AG Grid-level); nặng ở orchestration/traceability.

### 1.8 Harvey Vault — review tables, cùng mô hình Matrix

**(a) Studio là gì.** Vault chứa tới 100k docs; review table = "one row per document (or file group), one column per question"; cell chứa short answer + full reasoning + citations dạng [N] + verification/flag status; **user-edited value takes precedence over AI-generated value**; API thêm row (doc mới tự động chạy qua các cột sẵn có). [https://www.harvey.ai/platform/vault] [https://developers.harvey.ai/guides/review_tables]

**(b) Boundary.** Query/vault spawn table; table là review surface chính; assistant trả lời *trên* table (summarize/compare/isolate).

**(c) Workspace feel.** Workspace nghiệp vụ pháp lý đúng nghĩa: artifact = review table có audit trail, collaboration, DMS integration.

**(d) Engineering signals.** Giống Hebbia + thêm permissioning/DMS connectors. Không cần canvas hay editor phức tạp — grid + citation + override semantics là đủ. Đây là data point quan trọng cho EWCP: *studio cho enterprise review không cần nặng hơn một grid có provenance*.

### 1.9 CLEX (CMC C-AI Legal) — domain studio cho văn bản pháp luật VN

**(a) Studio là gì.** Trợ lý pháp lý khu vực công: tra cứu ngữ nghĩa trên 2M+ VBQPPL (có trích dẫn + hiệu lực tại thời điểm tra), soạn thảo dự thảo đúng cấu trúc/ngôn ngữ hành chính, thẩm định đối chiếu tính thống nhất, phát hiện xung đột/chồng chéo. Nền CMC-AI-Legal-32B + RAG + V-LegalBench. [https://cls.cmcai.vn/] [https://vnexpress.net/khoa-hoc-cong-nghe/ai4vn-2026/san-pham/clex-c-ai-legal-tro-ly-ai-phap-ly-cho-khu-vuc-cong-234] [https://viettimes.vn/ai-phap-ly-make-in-vietnam-tham-gia-tong-ra-soat-phap-luat-post204761.html]

**(b) Boundary & (c) workspace feel.** [suy luận từ mô tả nghiệp vụ] Hình dạng studio = document-centric: pane tra cứu/citation + drafting editor + báo cáo thẩm định/đối chiếu — tức *doc editor + citation rail + đối chiếu report*, không phải canvas. Workspace feel đến từ căn cứ pháp lý truy vết được, không phải từ surface lạ.

**(d) Engineering signals.** Nặng ở corpus/RAG/benchmark pháp luật; surface = doc editor + citation pane + diff/đối chiếu — commodity.

### 1.10 MISA AMIS + AVA — form-driven studio, AI nhúng vào form

**(a) Studio là gì.** AMIS Kế toán = app kế toán truyền thống: form chứng từ, sổ, báo cáo. AVA = trợ lý AI nhúng *vào từng nghiệp vụ*: gợi ý hạch toán, tự động hạch toán hóa đơn vào/ra, đối chiếu sao kê ngân hàng & công nợ, lập chứng từ tự động, lập tờ khai thuế, thiết kế mẫu in, hỏi đáp chuyên gia. [https://helpact.misa.vn/kb/tich-hop-agent-ava-ke-toan-tren-amis-ke-toan/] [https://amis.misa.vn/amis-ke-toan/]

**(b) Boundary.** Ngược với chat-first: **form là primary, AI là rail nhúng trong form**. Không có "chat front-door"; user ở trong chứng từ/báo cáo, AI điền/gợi ý/đối chiếu tại chỗ. "Con người giữ vai trò quyết định và kiểm soát, AI chủ động hỗ trợ." [vendor claim]

**(c) Workspace feel.** Đây là "complete workspace" nhất theo nghĩa truyền thống — toàn bộ nghiệp vụ sống trong domain UI; AI tăng tốc chứ không thay thế surface.

**(d) Engineering signals.** Giá trị nằm ở domain model (schema chứng từ, định khoản, báo cáo thuế) chứ không phải AI surface. AI plumbing = field-level suggestion + batch job. Bài học ngược cho EWCP: với nghiệp vụ có schema chặt (chứng từ, đối soát), *form/schema-driven studio với AI nhúng* tự nhiên hơn chat-front-door.

### 1.11 Cursor — chat là rail trong workspace, không phải cửa

**(a)** IDE: file tree + editor + agent panel; modes Ask (read-only) / Agent (edit+run) / Plan / Debug; Cmd-K inline edit tại cursor; diff view → apply; side chats. [https://cursor.com/docs/agent/overview] [https://cursor.com/help/ai-features/agent]

**(b)(c)** Studio-primary hoàn toàn: artifact = codebase; chat = panel phụ. User review diff trong editor, không trong chat.

**(d)** Editor sẵn có (VS Code fork); phần mới = diff-apply protocol + agent loop. EWCP ngược domain (non-IT) nhưng *pattern giữ nguyên*: chat rail + artifact-native review.

### 1.12 Notion — AI điền vào cấu trúc sẵn có (block + database cell)

**(a)** Doc = block editor; database = grid với properties. Notion AI: in-doc assist, AI Autofill trên database property (per-row AI fill: summary, extract, tag, translate; custom autofill multi-step), Notion Agent trên workspace. [https://www.notion.com/help/autofill] [https://www.notion.com/help/notion-ai-faqs]

**(b)(c)** Studio-primary: AI fill vào *cells/blocks* của artifact có cấu trúc — "agent output becomes editable artifact" bằng cách ghi vào schema (property/column), không phải render blob.

**(d)** Commodity surfaces (block editor + table); phần AI là property-level pipeline.

### 1.13 NotebookLM — research desk 3 pane: Sources | Chat | Studio

**(a)** "Studio" tên thật: panel phải gồm tiles sinh artifact derivative — Audio Overview, Video Overview, Mind Map, Reports (Briefing doc, Study guide, FAQ, Timeline); mỗi artifact có "view custom prompt"; nhiều artifact cùng loại; nghe audio trong khi duyệt artifact khác. [https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-new-features-december-2024/] [https://support.google.com/notebooklm/answer/16212820] [https://9to5google.com/2025/08/06/notebooklm-studio-redesign/]

**(b)** Sources = corpus; Chat = Q&A grounded có citation; Studio = *transform surface* — sinh artifact mới từ sources. Artifact ở đây chủ yếu read-only (ngoại trừ notes editor).

**(c)** Workspace feel đến từ *tri-pane co-presence*: đọc source, hỏi, và quay lại artifact sinh ra — cùng nhìn vào một corpus. Đây là mô hình rẻ nhất đạt cảm giác "workspace" — không cần editor thật.

**(d)** Panes + media generation + grounding; surface commodity, nặng ở TTS/slides pipeline.

### 1.14 Gemini Canvas — spawn đa dạng hóa artifact từ một output

**(a)** Panel cạnh chat: docs, code, apps; auto-save; edit code trực tiếp hoặc bằng prompt; share app qua link public (người xem tương tác được, copy về edit tiếp); export sang Google Docs/Slides/PDF. Đặc biệt: Deep Research xong → nút "Create" → transform report thành web page / infographic / quiz / audio overview. [https://support.google.com/gemini/answer/16047321] [https://gemini.google/overview/canvas/]

**(b)(c)** Chat spawn → canvas chứa artifact; "Create" menu = *artifact-type transformer* — một output nghiên cứu spawn ra nhiều studio-artifact khác nhau.

**(d)** Sandboxed app hosting + share-link infra là phần đáng giá nhất (artifact chạy được, share được); editor phần doc/code commodity.

---

## 2. Taxonomy studio types (deliverable 1)

| # | Studio type | Đặc trưng cấu trúc | Named examples |
|---|---|---|---|
| T1 | **Preview/artifact pane** | Pane cạnh chat: render + light edit + version selector + share. Artifact = renderable blob (doc/code/HTML). | ChatGPT Canvas, Claude Artifacts (legacy), Gemini Canvas, Manus output pane, v0/Bolt preview |
| T2 | **Editor-studio thật** | Editor đầy đủ của domain (design canvas, sheet engine, slide, doc block); agent điền vào document model sẵn có; artifact editable từng element. | Canva editor, Genspark Slides/Sheets/Docs, Claude Design/Slides/Docs (template artifacts), Gamma card editor, Notion, Cursor |
| T3 | **Grid-review studio** | Ma trận row=entity/doc × col=question/field; cell = answer+citation+verification; override của user thắng AI. | Hebbia Matrix, Harvey Vault review tables; Notion DB autofill là dạng lite |
| T4 | **Timeline/scene studio** | Asset library + sequence bar (reorder/trim/preview); prompt sinh material, timeline compose. | Google Flow Scenebuilder (CapCut/Descript cùng họ) |
| T5 | **Form/schema-driven studio** | Domain form/record chặt (chứng từ, hồ sơ, ticket); AI nhúng field-level: gợi ý, điền, đối chiếu; user quyết định trong form. | MISA AMIS+AVA; CLEX drafting (phần soạn/thẩm định) [suy luận]; mọi ERP/accounting UI |
| T6 | **Agent-machine console** | Pane = máy của agent (browser/terminal/files) stream realtime; take-over/handoff; artifact = kết quả trên máy đó. | Manus's Computer/My Computer, Claude Cowork (folders+tools), Devin |
| T7 | **Research desk (tri-pane)** | Sources | Chat | Studio transform tiles; artifact derivative read-only, grounded trên corpus. | NotebookLM |
| T8 | **Doc-dossier viewer** | Document/PDF viewer + side panel extracted fields + evidence highlight; dạng con của T1+T5, rất hay gặp trong chứng từ/OCR flow. | Harvey (doc+citation), các hệ OCR hóa đơn; CLEX tra cứu [suy luận] |

Nhận xét: không sản phẩm nào thắng bằng "một studio duy nhất". Mô hình thắng = **một front-door chat + registry các studio-type; artifact được route vào đúng type** (Genspark làm điều này theo suite; Claude/Gemini theo artifact type; NotebookLM theo transform tiles).

---

## 3. Pattern "chat → studio spawn" (deliverable 2)

### 3.1 Triggers quan sát được

. **Ngưỡng kích thước/độ phức tạp**: Canvas tự mở khi output >10 dòng hoặc phát hiện kịch bản cần revise. [OpenAI help]
. **Verb trong prompt**: "use canvas", "make a deck/sheet/app/site". [OpenAI/Claude/Gemini]
. **Suite/route chọn trước**: Genspark "New" menu → chọn Slides/Sheets/Docs; Gemini bấm "Canvas" dưới prompt bar. [genspark helpcenter, gemini overview]
. **Transform sau pipeline**: Deep Research xong → "Create" → web/quiz/infographic/audio (Gemini); NotebookLM Studio tiles sau khi có sources. Đây là spawn *từ artifact sang artifact*, không phải từ chat.
. **Agent kết thúc → artifact**: Manus/Genspark Super Agent trả finished artifact (deploy link, file, sheet); Claude Cowork session → files trong folders + artifacts view.
. **Template start không qua chat**: Claude Artifacts tab "New artifact"; NotebookLM tiles one-click.

### 3.2 Studio cho được gì mà chat không

- **Direct manipulation**: kéo-thả, trim, reorder, edit-in-place — thao tác không nói hết được bằng lời (Flow reorder, Canva drag, Gamma card).
- **Selection-scoped intent**: highlight đoạn + instruction ngắn (Canvas targeted edit, Claude "Edit with Claude") — nén được phần lớn vòng lặp "sửa chỗ này".
- **Structural ops**: sort/filter/group/pivot trên grid (Hebbia/Harvey) — chat không có affordance.
- **Persistent identity**: artifact có library, URL, version tree, share link — sống ngoài transcript (Claude Artifacts tab, Gemini share link, Harvey table API).
- **Verification affordance**: cell-level citation, verification flag, diff/version compare — trust được kiểm chứng *trên* artifact chứ không qua lời agent (Harvey/Hebbia; NotebookLM citation).
- **Export/interop**: pptx/xlsx/docx/pdf — chat chỉ cho text; studio cho định dạng doanh nghiệp dùng được.
- **Multi-artifact state**: nhiều artifact cùng loại tồn tại song song (NotebookLM reports), handoff artifact→artifact (Genspark sheet→slides).

### 3.3 Boundary ở đâu — và khi nào nó đảo chiều

Quan sát chung: **chat sở hữu intent; studio sở hữu state**. Chat diễn tả "làm gì/tại sao", studio diễn tả "hiện trạng artifact".

Dấu hiệu phân biệt "complete workspace" vs "chat with previews" — 4 test (tổng hợp từ các sản phẩm trên, [suy luận]):

. **Artifact có editable bằng tay** (không qua chat)? Canva/Gamma/Sheets: có. Preview thuần: không.
. **Artifact có persistence ngoài conversation** (library/URL/version)? Claude Artifacts, Harvey table: có.
. **Agent callable từ trong studio trên selection** (không chỉ prompt toàn cục)? Canvas/Claude: có.
. **Đảo chiều quan hệ**: studio primary, chat thu nhỏ thành rail/copilot *trong* studio (Cursor agent panel, AVA nhúng form, Canva AI side nav). "Chat with previews" = chat primary, artifact là attachment; "workspace" = artifact primary, chat là rail.

EWCP muốn "complete workspace cho non-IT" → mục tiêu không phải build editor phức tạp, mà là **đạt 4 test trên cho artifact nghiệp vụ**: artifact nghiệp vụ editable + persistent + agent callable trên selection + chat là rail trong domain surface.

---

## 4. Bảng đối soát: studio type × engineering weight × fit cho business artifacts EWCP (deliverable 3)

Engineering weight: 1 = commodity OSS lắp là chạy; 5 = multi-year engineering (Canva-level). Fit: ●●● rất hợp / ●● khả dụng / ● yếu.

Ba artifact nghiệp vụ EWCP (định nghĩa từ context EWCP):
- **Đối soát table**: bảng reconciliation — nhiều record × nhiều câu hỏi/kiểm tra, cần citation + flag + override. → bản chất *chính là review table của Harvey/Hebbia*.
- **Chứng từ dossier**: hồ sơ chứng từ — document(s) gốc + fields trích xuất + bằng chứng + trạng thái nghiệp vụ. → bản chất *doc-viewer + form + evidence*.
- **Manifest card**: verification manifest — card có cấu trúc: checks, status, provenance hash, findings; cần render đẹp + version/diff. → bản chất *structured card/panel*.

| Studio type | Eng weight (1–5) | Đối soát table | Chứng từ dossier | Manifest card | Ghi chú |
|---|---|---|---|---|---|
| T3 Grid-review | **3** | ●●● — đúng bản sao Harvey/Hebbia | ●● — row = dossier, col = field check | ● — quá mức cần thiết | Fit cao nhất cho đối soát. Cần: virtualized grid + per-cell job + citation overlay + user-override-wins. |
| T8 Doc-dossier viewer | **2** | ● | ●●● — PDF gốc trái, fields phải, citation nhảy về trang | ●● | pdf.js + highlight + form panel. Mẫu đã được chứng minh ở legal/finance review. |
| T5 Form-driven | **2–3** | ●● — form-in-table | ●●● — chứng từ = form + evidence | ●●● — manifest = form/cards có status + diff | Schema-driven form (JSON-schema → UI) + field-level AI. Đường MISA: AI nhúng trong form, người duyệt. |
| T1 Preview/artifact pane | **2** | ● | ●● | ●●● — render manifest thành card/markdown + version + share | Commodity nhất; đủ cho manifest card + report artifact. Không đủ cho đối soát. |
| T7 Research desk tri-pane | **2** | ● | ●● | ●● | Hợp cho "dossier from corpus" (sources = chứng từ gốc); artifact read-only. |
| T2 Editor-suite thật | **4–5** | ●● (sheet engine) | ● | ● | Quá nặng cho 3 artifact này; chỉ đáng nếu EWCP ship "editable deliverable" dạng doc/sheet/slide cho khách. |
| T6 Agent-machine console | **4** | ● | ● | ● | Giá trị là transparency/trust, không phải editing; EWCP đã có WorkRun trace — pane này *đã tồn tại một phần*. |
| T4 Timeline/scene | **5** | ● | ● | ● | Không liên quan domain nghiệp vụ. Bỏ. |

**Kết luận đối soát**: combo khuyến nghị = **T1 (manifest/report card) + T3 (đối soát) + T8/T5 (chứng từ dossier + form duyệt)** — tổng surface-weight ~7/20, toàn bộ commodity-feasible. Tránh T2/T4.

---

## 5. Commodity vs genuinely hard (deliverable 4)

### 5.1 Commodity — cloneable từ OSS / pattern đã public

| Nhu cầu surface | OSS/pattern commodity | Mức độ "xong" |
|---|---|---|
| Doc editor | TipTap/ProseMirror, Lexical, Slate | Cao — production-proven |
| Code editor | Monaco, CodeMirror 6 | Cao |
| Data grid (đối soát) | AG Grid (community đủ cho nhiều case; enterprise cho pinning/large-set), TanStack Table, Glide Data Grid | Cao |
| Spreadsheet engine | Univer (open-source spreadsheet engine, formulas/collab), HyperFormula, Fortune-Sheet; SheetJS/exceljs cho I/O | Trung — Univer giảm mạnh chi phí "sheet thật" |
| Sandbox preview | iframe + CSP + postMessage bridge (mọi artifact pane đều làm vậy) | Cao |
| PDF viewer + citation highlight | pdf.js, react-pdf, Nutrient/PSPDFKit (trả phí) | Cao |
| Versioning | snapshot list + diff (diff-match-patch / text-diff); per-artifact version tree | Cao — pattern đơn giản |
| Form-driven UI | react-jsonschema-form, Formily, survey.js | Cao |
| Node/graph canvas (nếu cần) | React Flow, tldraw SDK | Cao-trung |
| Real-time collab | Yjs (+ y-prosemirror/y-monaco bindings) | Trung — protocol xong, polish là grind |
| Export office | PptxGenJS, docx (npm), SheetJS, exceljs | Trung — generate mới dễ, *round-trip* khó (xem dưới) |
| Artifact library/share | CRUD + share link — bài toán web thường | Cao |

### 5.2 Genuinely hard — đừng nhầm là commodity

. **Design canvas / creative editor** (Canva-level): renderer perf, hit-testing, snapping, undo semantic — multi-year. EWCP không cần.
. **Video/audio timeline**: WebCodecs + playback + models — domain media, không phải domain EWCP.
. **Round-trip export fidelity** (pptx/xlsx/docx mở lại vẫn đúng): khác hẳn "generate file". Gamma/Claude/Genspark trả tiền lớn cho điều này [suy luận từ mức độ họ nhấn "editable .xlsx/PowerPoint"]. Nếu EWCP export chứng từ/báo cáo, chuẩn bị cho chi phí fidelity, không chỉ "sinh file".
. **Agent surgical-edit protocol trên rich artifact**: "highlight + lệnh → sửa đúng chỗ, giữ nguyên phần còn lại" — bài toán đã được Canvas/Artifacts chứng minh *tồn tại*, nhưng chất lượng nằm ở eval + model harness chứ không phải UI. Medium-hard; đây là chỗ EWCP *nên* đầu tư vì nó xuyên suốt mọi studio.
. **Cell-level provenance/auditability ở scale**: Harvey/Hebbia không khó ở grid, khó ở *mỗi ô phải truy vết được về đoạn tài liệu + reasoning + verification state* — đây là data pipeline + traceability problem, trùng với thế mạnh VerificationManifest của EWCP.
. **Cloud sandbox + takeover UX** (Manus/Cowork): infra nặng; EWCP đã có runtime riêng nên một phần đã có sẵn.
. **Domain correctness** (MISA/CLEX): surface thì commodity, nhưng schema chứng từ, định khoản, hiệu lực văn bản là năm-tháng domain work. Studio surface là phần dễ của domain product — đừng over-invest vào surface, under-invest vào domain model.

### 5.3 Insight cuối cho EWCP

- Pattern frontier hội tụ về: **chat = router/intent; studio per artifact-type; artifact = durable object có ID, version, share, export; agent callable trên selection trong studio.**
- Với 3 artifact nghiệp vụ (đối soát, chứng từ dossier, manifest card): **toàn bộ studio surface nằm trong vùng commodity** — grid+citation (Harvey-lite), doc-viewer+form (dossier), card+version (manifest). Engineering risk của EWCP không nằm ở surface, nằm ở (4) surgical-edit protocol và (5) provenance pipeline — trùng đúng chỗ EWCP đang có moat (VerificationManifest, WorkRun attestation).
- Điểm khác biệt chiến lược EWCP có thể tận dụng mà không vendor nào trong list làm nổi bật: **mỗi cell/card/field trong studio gắn manifest-attested provenance** — biến "auditability" thành primitive của studio, không phải feature add-on. Harvey/Hebbia gần nhất nhưng họ bán cho legal/finance analyst, không phải generic control plane. [suy luận]

---

## Nguồn chính

- Canva Magic Design/Canva AI: https://www.canva.com/help/using-magic-design/ ; https://www.canva.com/help/use-magic-design/ ; https://www.canva.com/magic-design/
- Genspark: https://www.genspark.ai/blog/genspark-ai-workspace-6 ; https://www.genspark.ai/helpcenter/super-agent ; https://www.genspark.ai/helpcenter/ai-sheets ; https://www.genspark.ai/tools/ai-spreadsheet-generator
- Google Flow: https://blog.google/innovation-and-ai/products/google-flow-veo-ai-filmmaking-tool/ ; https://support.google.com/flow/answer/16935718
- OpenAI Canvas: https://openai.com/index/introducing-canvas/ ; https://help.openai.com/en/articles/9930697-what-is-the-canvas-feature-in-chatgpt
- Claude: https://claude.com/features/artifacts ; https://claude.com/product/cowork ; https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them ; https://support.claude.com/en/articles/14729249-use-artifacts-in-claude-cowork ; https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork ; https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude
- Manus: https://help.manus.im/en/articles/11711218-how-can-i-take-over-manus-browser-or-vs-code ; https://agents.chainofthought.xyz/p/the-watt-moment-manus-ai-and-the-rise-of-general-purpose-agents
- Hebbia: https://www.hebbia.com/product ; https://www.hebbia.com/blog/introducing-matrix-the-interface-to-agi ; https://www.hebbia.com/blog/divide-and-conquer-hebbias-multi-agent-redesign
- Harvey: https://www.harvey.ai/platform/vault ; https://developers.harvey.ai/guides/review_tables
- CLEX: https://cls.cmcai.vn/ ; https://vnexpress.net/khoa-hoc-cong-nghe/ai4vn-2026/san-pham/clex-c-ai-legal-tro-ly-ai-phap-ly-cho-khu-vuc-cong-234 ; https://viettimes.vn/ai-phap-ly-make-in-vietnam-tham-gia-tong-ra-soat-phap-luat-post204761.html
- MISA: https://helpact.misa.vn/kb/tich-hop-agent-ava-ke-toan-tren-amis-ke-toan/ ; https://amis.misa.vn/amis-ke-toan/
- NotebookLM: https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-new-features-december-2024/ ; https://support.google.com/notebooklm/answer/16212820 ; https://9to5google.com/2025/08/06/notebooklm-studio-redesign/
- Gemini Canvas: https://support.google.com/gemini/answer/16047321 ; https://gemini.google/overview/canvas/
- Cursor: https://cursor.com/docs/agent/overview ; https://cursor.com/help/ai-features/agent
- Notion: https://www.notion.com/help/autofill ; https://www.notion.com/help/notion-ai-faqs
- Gamma: https://gamma.app/products/presentations ; https://gamma.app/explore/content/guides/how-gamma-maps-content-directly-to-slides-using-its-card-system
