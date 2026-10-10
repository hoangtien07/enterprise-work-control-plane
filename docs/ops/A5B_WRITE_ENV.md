# A5b governed-write env surface

Where the write path's knobs live (parsed once at `create_app` /
first call — no hot reload; restart to change).

| Env var | Parsed at | Default | Meaning |
|---|---|---|---|
| `EWCP_EXTERNAL_WRITE_ALLOWLIST` | `app.py:427` (app boot) | empty → deny-all | Comma-separated `outcome_type`s allowed to register `side_effect_class="external_write"`. ADR 0007 §7 admission list — founder-set; the only unlock. `erp_write_po` registers only when named here. |
| `EWCP_WRITE_APPROVERS` | `app.py:439` | empty → any authenticated principal | Comma-separated approver principals (`user:<u>@tenant:<t>`) allowed to bind a write approval. Set it in prod. |
| `EWCP_WRITE_ALLOW_SELF_APPROVAL` | `app.py:518` | unset → approver≠requester enforced | `1` = demo-lane opt-out; never in prod. |
| `EWCP_ERP_BASE_URL` | `ErpWriteClient.from_env` (execute-time, per dispatch) | unset → `ErpConfigError` → 422 `write_client_unconfigured` | G1′ site URL, e.g. `http://localhost:8080`. |
| `EWCP_ERP_API_KEY` | same | same | Token auth user — the scoped agent (`ewcp-agent@ewcp.dev` on G1′), never Administrator. |
| `EWCP_ERP_API_SECRET` | same | same | Paired secret. |

Related read-side vars (unchanged, `erp_reads`): same `EWCP_ERP_*`
names — the write client shares the read client's env convention by
design. Seal: `EWCP_SEAL_KEY`/`EWCP_SEAL_KEY_ID`/`EWCP_SEAL_KEY_PREVIOUS`
(ops/SEAL_KEY_ROTATION.md). Auth: `EWCP_TENANT_KEYS`, `EWCP_REQUIRE_AUTH`.

Live recipe + trace evidence: `docs/A5B_E2E_EVIDENCE.md`.
