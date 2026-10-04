# ADR 0001: VerificationManifest.seal — HMAC authenticity trên manifest

- Status: accepted
- Date: 2026-10-04
- Deciders: founder (+ session Devin)

## Context

Devin Review (PR #23, SEC-4): `/verify` chỉ recompute `manifest_hash` —
sha256 không khóa. Bất kỳ ai cũng tự chế được evidence export có
`manifest_hash` nhất quán → verdict PASS cho manifest giả mạo. Tức moat
"verify-by-them" trên deploy demo chứng minh được integrity nhưng không
chứng minh được authenticity — phản lại chính value prop demo.

## Decision

`VerificationManifest` thêm field `seal: str | None` — HMAC-SHA256 của
`manifest_hash` dưới deploy key `EWCP_SEAL_KEY`, tính trong
`VerificationManifest.seal()` (kernel), persist cột `seal` (migration
ALTER TABLE), export trong `_manifest_view`. `/verify` khi có key: fail
closed — manifest thiếu/sai seal → FAIL kèm `seal_ok: false`. Không có
key (dev): seal = null, `seal_ok = null` (authenticity unprovable, báo
rõ). `EWCP_REQUIRE_AUTH` buộc `EWCP_SEAL_KEY` — deploy có auth mà verify
không seal là security theater.

`manifest_hash` giữ sha256 canonical như cũ (integrity); seal là lớp
authenticity phía trên — additive, backward-compatible với manifest đã
seal trước đây (seal=null → vẫn verify integrity được, không chứng minh
được nguồn).

## Alternatives considered

- **Ed25519/public-key signature** — đúng cho verify-offline-by-them
  (bên thứ ba không qua service). Chưa làm: cần keypair management +
  publish public key; HMAC đủ cho /verify phía server hiện tại. Nâng cấp
  khi yêu cầu verify hoàn toàn offline xuất hiện.
- **Server-side manifest_hash lookup** (verify tra store) — rẻ nhưng chỉ
  verify được manifest của chính instance đó; evidence export xách sang
  instance khác/máy khách fail. Moat cần portable verification.
- **Giữ nguyên, document caveat** — từ chối: forge PASS là lỗ hổng đúng
  chỗ demo show.

## Consequences

Được: `/verify` chặn được manifest giả mạo trên deploy có seal key; seal
key là secret thứ hai cần provision (`fly secrets`), rotate = đổi env +
manifests cũ không reseal được (accept: seal chỉ có ý nghĩa tại thời
điểm niêm phong). Mất: dev không key thì `seal_ok = null` — UI/demo phải
diễn giải "không chứng minh được nguồn" thay vì im lặng pass.

## Falsifier

Sai khi: khách/kiểm toán cần verify manifest *ngoài* service (offline,
không có seal key) — HMAC không verify được bên thứ ba → nâng Ed25519.
Quan sát: request "verify không cần server" từ ≥1 buyer pilot. Người
quan sát: founder.
