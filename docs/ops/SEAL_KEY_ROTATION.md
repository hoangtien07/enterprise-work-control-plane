# Seal key rotation — EWCP_SEAL_KEY

Manifest seal = `HMAC-SHA256(manifest_hash)` dưới `EWCP_SEAL_KEY`
(ADR 0001). Mỗi manifest còn ghi `key_id` — tên key đã seal nó
(ADR 0005, metadata advisory). Rotation = đổi key ký mà manifest cũ
vẫn verify được, nhờ verify-ring: mọi request `/verify` thử toàn bộ
key đang cấu hình, không chỉ key hiện tại.

## Biến môi trường

| Biến | Vai trò |
|---|---|
| `EWCP_SEAL_KEY` | Key ký **hiện tại**. Bắt buộc khi `EWCP_REQUIRE_AUTH=1`. |
| `EWCP_SEAL_KEY_ID` | `key_id` stamp vào manifest mới (vd `k2026-10`). Đổi mỗi lần rotate — đặt tên có ngày để audit dễ đọc. |
| `EWCP_SEAL_KEY_PREVIOUS` | Key đã retire, verify-only: `kid=secret,kid2=secret2`. Không ký manifest mới. |

Quy tắc: `key_id` label trong manifest chỉ để đọc/audit — verify thử
toàn ring nên nhãn sai không forge được verdict (HMAC vẫn phải khớp).

## Procedure rotate

1. **Mint key mới**: `openssl rand -hex 32` → secret mới `S_new`, id
   `k<YYYY-MM>` (vd `k2026-11`).
2. **Mở verify window**: deploy với
   `EWCP_SEAL_KEY=S_new`, `EWCP_SEAL_KEY_ID=k<YYYY-MM>`,
   `EWCP_SEAL_KEY_PREVIOUS="<old_id>=<S_old>"` (giữ mọi key còn manifest
   phụ thuộc; nhiều đợt rotate nối tiếp → list phẩy).
   Manifest mới seal bằng `S_new`; manifest cũ vẫn `seal_ok=true` vì
   ring chứa `S_old`.
3. **Canh cửa sổ**: trước khi retire `S_old`, kiểm manifest còn phụ
   thuộc — `SELECT DISTINCT key_id FROM manifests` (sqlite);
   `key_id IS NULL` = manifest thời trước M-EA5, vẫn verify bằng bất kỳ
   key nào trong ring khớp (seal input giữ nguyên nên manifest tiền-ADR5
   verify y hệt). Retention sweep xóa manifest cùng run — cửa sổ tự
   thu hẹp theo `EWCP_RETENTION_DAYS`.
4. **Đóng cửa sổ**: khi không còn manifest nào cần `S_old` (hoặc chấp
   nhận manifest cũ thành unverifiable-by-seal), xóa entry khỏi
   `EWCP_SEAL_KEY_PREVIOUS` và deploy lại. Manifest đó vẫn trả về
   `manifest_ok` (integrity) nhưng `seal_ok=false` — fail closed về
   authenticity, không giả được PASS.
5. **Khi nghi lộ key**: rotate ngay theo bước 1–2, đóng cửa sổ sớm hơn —
   manifest cũ dù sao đã nghi được ký giả; re-seal bằng cách rerun +
   close lại run mới (không re-seal manifest cũ — sealed record là
   immutable).

## Giới hạn đã biết

- `key_id` không nằm trong `manifest_hash` lẫn seal input — sửa nhãn
  trong DB chỉ đổi metadata, không đổi verdict (xem ADR 0005 §Alternatives).
- Verify-ring = HMAC symmetric: bên thứ ba verify offline vẫn cần key —
  asymmetric/DSSE là debt (ADR 0001, trigger: portability thật).
