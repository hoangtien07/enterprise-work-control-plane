# R2-10 delegated Frappe identity contract (K/E)

Status: implementation candidate; Product integration and disposable-site
verification are separate gates. This contract does not grant ERP access or
change any EWCP capability, mandate, approval, idempotency, audit, or finance
policy.

## Identity and trust

The Product server maps `(tenant_id, authenticated Product user id)` to a
server-held Frappe OAuth grant. At callback it derives the Frappe subject from
`frappe.auth.get_logged_user` under the exchanged bearer and verifies that the
Frappe profile subject agrees. The K tenant API key authenticates the
P-to-K service channel; `X-Ewcp-Actor` is only an audit assertion from that
trusted server. Neither the actor label nor the Frappe subject header grants
ERP permission. The Frappe bearer is the authority and K checks its live
`get_logged_user` result against the subject supplied by Product's binding.
Browser/model input is never an identity or token source.

Frappe's documented OAuth2 API supports authorization-code exchange,
optional PKCE, refresh-token exchange, revocation, and OpenID profile claims.
This establishes protocol compatibility from documentation; the deployed
site's OAuth client settings and live callback remain unverified. Product must
bind `(tenant, authenticated EWCP user id, Frappe site/issuer, Frappe user)`
only after the callback's bearer resolves to that Frappe user. Store access and
refresh tokens encrypted server-side, refresh/rotate inside that binding, and
revoke/delete the grant on disconnect or account/session revocation. A failed
refresh, revoke, subject check, or tenant/site binding yields no K request.
See [Frappe OAuth2](https://docs.frappe.io/framework/user/en/guides/integration/rest_api/oauth-2)
and [Frappe REST authentication](https://docs.frappe.io/framework-git/rest-api/authentication).

## P-to-K calls

For personal ERP reads, Product calls `POST /outcomes/erp_reads/run` with:

- `X-Ewcp-Api-Key`: tenant service key, sent over HTTPS (loopback HTTP only in
  local development);
- `X-Ewcp-Actor: user:<Product user id>`: audit assertion minted from the
  authenticated server session;
- `X-Ewcp-Delegated-ERP-Token`: current access token resolved from the
  server-side `(tenant, Product user, Frappe site)` binding;
- `X-Ewcp-Delegated-ERP-Subject`: the stored Frappe username bound at callback.

For governed `erp_write_po`, the proposal/approval flow remains unchanged. The
same four headers are required on `POST /workruns/{workrun_id}/execute`, after
the existing proposal hash, deny-use tombstone, mandate, approval, and expiry
checks. K verifies the token subject immediately before the ERP client sends
the read/write request. The bridge and Frappe then enforce the current user's
document permission on that request.

K uses the tenant key before accepting these headers. The bearer exists only in
the ASGI request and a request-scoped `ContextVar`; it is not copied to
`TaskRequest`, WorkRun/checkpoint, audit payload, response, or logs. K does not
refresh or persist it. A P binding service owns refresh, rotation, and revoke.
K's operational log records tenant, WorkRun id, and the Frappe
identity-verification request id; it deliberately omits both Frappe username
and Product actor label. The actor ownership label remains in WorkRun context
for access control. Frappe's own audit trail records the actual ERP user.

## Fail-closed and compatibility

- Missing actor, token, or subject: HTTP 401 before ERP dispatch.
- Expired/revoked token or subject mismatch: no ERP operation; authentication
  failure (read error 401, write bridge failure 502 in this candidate).
- Frappe outage/invalid response: no ERP operation; upstream failure.
- Personal ERP calls never fall back to `EWCP_ERP_API_KEY` /
  `EWCP_ERP_API_SECRET`. The legacy environment credential path remains only
  for non-personal/internal pack use outside the personal API scopes.
- ERP reads bypass stored-result idempotency replay so each use reaches Frappe
  and re-evaluates current permission. Governed writes keep their existing
  idempotency and reconcile-by-key contract.

## Personal ERP WorkRun result reads

K stores the trusted P actor label on a personal `erp_reads` WorkRun as an
ownership label only; the delegated bearer and Frappe username are not stored.
`GET /workruns/{id}`, `/outcome`, `/deliverables/{id}`, `/manifest`, `/evidence`,
`/evidence.zip`, `/tasks/{thread_id}`, `/audit/trace/{workrun_id}`, and full
`/verify/{manifest_hash}?full=1` require the same tenant and actor. For
personal ERP runs K then returns 403 even to the owner because these routes currently cannot
recheck current Frappe permission for every source reference in the stored or
derived result. Missing/legacy ownership binding and another actor are hidden
as 404. This also denies a revoked or expired user; the result is never
released based only on permission at invoke time. Retained audit traces keep
the outcome classification needed to deny purged personal ERP trace reads;
the purged trace is hidden as 404 because its owner binding has been deleted.
Other outcome types retain their existing tenant-scoped behavior.

Migration requirement: P must not depend on these stored-result GET routes for
personal ERP content. A future result-delivery path must carry the current
server-resolved delegated grant, bind the same actor/tenant, resolve complete
source refs, and recheck every ref with Frappe at use time; unknown or
unresolvable provenance stays denied. The default redacted verify permalink
remains unchanged. The current POST response is only the run view and does not
make this deferred result path available.

## E bridge evidence

The reviewed E main candidate is `81c9855a66cf87ce0ab25fe2c3ff93f88c6815b3`.
The bridge uses `frappe.session.user`, checks `EWCP Write` plus
`frappe.has_permission(..., user=frappe.session.user)`, and performs the narrow
draft Purchase Order operation. With a Frappe OAuth Bearer, Frappe supplies
that session user per request. No shared ERP API-key fallback is part of this
K/E contract. This is inspected source evidence; disposable-site behavior is
still required before claiming live verification.
