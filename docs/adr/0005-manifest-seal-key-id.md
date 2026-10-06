# ADR 0005: VerificationManifest.key_id — seal key bookkeeping + rotation window

- Status: accepted
- Date: 2026-10-06
- Deciders: founder (+ session Devin)

## Context

`EWCP_SEAL_KEY` là một env key duy nhất (ADR 0001). Rotation đòi hỏi
đổi key mà manifest đã seal bằng key cũ vẫn verify được — hiện không có
cách nào biết manifest nào seal bằng key nào, và verify chỉ thử đúng 1
key → đổi key là mất khả năng chứng minh manifest cũ (fail closed).
Roadmap M-EA5 yêu cầu `key_id` trên manifest header + multi-key verify
window (`docs/strategy/EXEC_AGENT_ROADMAP.md` §M-EA5; council §5.1 #10
ghi "key-id header + rotation doc" là debt đã nhận).

## Decision

`VerificationManifest` thêm field optional `key_id: str | None`
(**additive** — không vào `manifest_hash`, không đổi seal input; seal
vẫn `HMAC-SHA256(manifest_hash)`). `EWCP_SEAL_KEY_ID` đặt tên key hiện
tại, stamp vào manifest mới qua `VerificationManifest.create()`; persist
cột `manifests.key_id` (ALTER TABLE migration theo pattern `seal`).
`EWCP_SEAL_KEY_PREVIOUS` (`kid=secret,kid2=secret2`) giữ key đã retire
trong verify-ring: `/verify` + `/verify/{hash}` thử toàn bộ key được
cấu hình — bất kỳ key nào khớp thì `seal_ok=true`. `key_id` là advisory
metadata (ops biết manifest nào còn phụ thuộc key nào trước khi retire);
authenticity chỉ do HMAC quyết — sửa label không forge được PASS vì
verify thử toàn ring. Rotation procedure: `docs/ops/SEAL_KEY_ROTATION.md`.

## Alternatives considered

- **Bind `key_id` vào seal input** (`HMAC(key_id:manifest_hash)`) — seal
  chứng minh được key nào ký, nhưng đổi formula theo trạng thái field và
  verify phải thử cả hai dạng; lợi ích thực tế ~0 vì verify vẫn try-all
  ring. Giữ seal input nguyên → manifest cũ verify y hệt, diff tối thiểu.
- **`EWCP_SEAL_KEYS` map duy nhất thay 2 env** — breaking đổi env đang
  deploy; giữ `EWCP_SEAL_KEY` nguyên vai trò, thêm biến phụ.
- **Asymmetric/DSSE** — vẫn debt (ADR 0001), trigger = portability thật.

## Consequences

Được: rotation an toàn (key cũ verify tới khi retire), audit trail biết
manifest seal bằng key nào, không breaking cho manifest/DB hiện có.
Mất: `key_id` label không được seal attest — DB tamper có thể đổi nhãn
(nhưng không forge verdict được, chỉ sai metadata); theo dõi trong
falsifier.

## Falsifier

Nếu một manifest có `seal_ok=true` mà không key nào trong ring hiện tại
hoặc previous tạo ra seal đó → binding sai, phải xem lại. Test
`test_unknown_key_id_label_does_not_forge_verdict` pin hành vi này; bất
kỳ report nào về verify-mismatch trong rotation window → reopen.
