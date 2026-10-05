# Email intake — email kèm đính kèm -> governed intake (P2a spike)

Tenant gửi email tới địa chỉ nhận của mình (vd `inbox+demo@corp.vn`);
một mail relay của tenant POST raw RFC822 sang `POST /intake/email`.
EWCP parse MIME, kiểm sender allowlist, map đính kèm vào input slots
của outcome đã route — rồi đi qua **cùng intake lane với `/tasks`**:
router -> WorkRun -> `AWAITING_INPUT`/ask-back nếu thiếu file, execute
+ decisions nếu đủ. Không có đường bypass nào.

Thiết kế chọn webhook-MIME thay IMAP poller: EWCP giữ stateless (không
lưu mailbox creds, không poll loop, không SMTP reply path), tenant dùng
MTA sẵn có để forward — giữ nguyên constraint "data lưu tại doanh
nghiệp" (self-hosted Postfix/Stalwart không qua SaaS thứ ba; Mailgun/
SES chỉ là một lựa chọn relay). Phần lõi `kernel/email_ingest.py`
(parse, allowlist, map slot, idem-key) là thứ một IMAP poller v2 tái
dùng nguyên.

## Endpoint

`POST /intake/email` — hai contract:

| Content-Type | Payload |
|---|---|
| `message/rfc822` | raw MIME bytes (body) |
| `multipart/form-data` hoặc `application/x-www-form-urlencoded` | field `mime` hoặc `body-mime` (Mailgun inbound post dạng này) |

Response = run view của `/tasks` (`status`, `workrun_id`,
`pending_questions`, `deliverables`…) cộng `unmapped_attachments`
(nếu có). Unroutable intent -> `{status: "clarify", clarify_question}`
(200). `Idempotent-Replay: true` khi Message-ID trùng (relay retry).

## Config (env — fail-closed)

| Env | Nghĩa |
|---|---|
| `EWCP_EMAIL_TOKENS` | credential -> tenant, cùng dual-format của `EWCP_TENANT_KEYS`: JSON `{"tok": "demo"}` hoặc `tok:demo,tok2:acme`. **Rỗng -> endpoint 404 (không tồn tại).** |
| `EWCP_EMAIL_SENDERS` | tenant -> sender allowlist: JSON `{"demo": ["ketoan@corp.vn", "*@corp.vn"]}` hoặc `demo:a@b.c|*@corp.vn`. **Tenant không có entry -> mọi sender 403.** |
| `EWCP_EMAIL_MAX_BYTES` | cap raw MIME (default 25 MB) -> 413 |
| `EWCP_EMAIL_MAX_ATTACHMENTS` | cap số file đính kèm (default 20) -> 413 |
| `EWCP_EMAIL_MAX_TEXT` | cap subject+body đưa vào router (default 4000 chars) |

Header auth: `X-Ewcp-Email-Token: <token>` hoặc `Authorization: Bearer
<token>`. Token là credential của relay — khác miền với
`EWCP_TENANT_KEYS` (key của client UI). Một relay có thể cầm nhiều
token (mỗi tenant một).

## Quy tắc map đính kèm -> input slot

Outcome được route từ **subject + body** (router hiện có — keyword
hoặc LLM gateway, LLM chỉ thấy intent text, không thấy raw MIME).
Sau khi có spec, mỗi file đính kèm map vào `requires_inputs`:

1. **Tên khớp slot**: stem file == tên input hoặc bắt đầu
   `<input>_`/`<input>-` — vd `receipts-t9.xlsx` -> slot `receipts`,
   `po_files_0925.pdf` -> `po_files`.
2. **Extension duy nhất**: chỉ đúng một input chấp nhận ext đó —
   vd `.zip` -> `invoices_zip`, `.pdf` trong `three_way_match` ->
   `po_files`.
3. Còn lại -> `unmapped_attachments` trong response (mơ hồ: `.xlsx`
   khớp cả `po_files` lẫn `receipts`; lạ: `.png`). **Không đoán.**
   Convention cho tenant: đặt tên file theo slot khi gửi pack nhiều
   input cùng loại.

Zip đính kèm unpack theo `entry_accept` của slot (cùng
`_read_zip_payloads` với multipart lane) — cap zip/entry/total giữ
nguyên; non-zip cap theo `max_books_bytes`. Một slot đơn (`multiple`
off) nhận >1 file -> 422.

Governance: thiếu required input -> run `awaiting_input` +
`missing_input` decision (tenant upload nốt qua workbench). Intent
hash `sha256[:16]` chứ không lưu subject; sender chỉ lưu
`email_sender_hash` trong context; metric `route_via="email"` —
clarify mở của tenant được resolve `converted` (email là demand của
con người, khác machine fire `route_via="schedule"`).

## Tenant setup — relay nào cũng được miễn POST raw MIME

- **Postfix (self-hosted)** — pipe map: trong `master.cf` thêm service
  `ewcp unix - n n - - pipe flags= user=ewcp argv=/usr/local/bin/ewcp-mail.sh`;
  script đọc stdin rồi `curl -sS -X POST "$EWCP_URL/intake/email" -H
  "Content-Type: message/rfc822" -H "X-Ewcp-Email-Token: $TOK"
  --data-binary @-`; `transport_maps` trỏ `inbox.corp.vn` -> `ewcp:`.
- **Mailgun inbound** — Routes -> forward URL `POST /intake/email`;
  Mailgun post multipart gồm `body-mime` (raw message) — endpoint đọc
  trực tiếp field này. Lưu ý residency: mail đi qua SaaS.
- **SES inbound** — nhận mail -> SNS/S3 -> Lambda nhỏ POST raw MIME.
- **M365/Exchange** — mail flow rule -> Power Automate/connector ->
  HTTP POST raw MIME (hoặc Graph API poller tự viết -> POST).

## Còn lại cho v2

- **IMAP poller** trong lifespan (như scheduler): tenant cấp
  app-password, `Scheduler`-style `tick()` gọi `parse_mime` +
  `map_attachments` nguyên trạng; kèm SMTP reply mang link
  `/verify/<manifest_hash>`/status.
- **Reply email** (verify/status link) — v1 trả run view đồng bộ cho
  relay; reply SMTP cần creds riêng, chưa nằm trong budget.
- DKIM/SPF verdict từ relay -> tham số allowlist nâng cao (hiện trust
  boundary = token + sender allowlist; sender spoofable nếu relay
  không check DKIM — tenant phải bật check ở MTA).
