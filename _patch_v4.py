import ast

# --- erp_delegation.py: request_base field + call kwarg ---
p = "src/ewcp/erp_delegation.py"; s = open(p, encoding="utf-8").read()
s = s.replace("""    site: str | None = field(repr=False, default=None)  # None only legacy""",
"""    site: str | None = field(repr=False, default=None)  # None only legacy
    request_base: str | None = field(repr=False, default=None)  # immutable
    # factory site-config base — never re-read from env per call""")
s = s.replace("""    auth_kind: str | None = None,
    material: str | None = None,
    site: str | None = None,""", """    auth_kind: str | None = None,
    material: str | None = None,
    site: str | None = None,
    request_base: str | None = None,""")
s = s.replace("""        workrun_id=workrun_id,
        site=site,
    )""", """        workrun_id=workrun_id,
        site=site,
        request_base=request_base,
    )""")
open(p, "w", encoding="utf-8").write(s)

# --- erp_writes/_request: scheme, passthrough, pin, 3xx ---
p = "src/ewcp/outcomes/erp_writes/client.py"; s = open(p, encoding="utf-8").read()
old = """            from ewcp.erp_delegation import (
                current_delegated_erp_context,
                verify_delegated_erp_identity,
            )

            context = current_delegated_erp_context()
            if context is None or not context.access_token:
                raise WriteBridgeError(
                    "delegated Frappe identity is not available in this request"
                )
            headers["Authorization"] = f"Bearer {context.access_token}"
            try:
                verify_delegated_erp_identity(
                    self._http,
                    base_url=self.base_url,
                    context=context,
                    headers=headers,
                )
            except RuntimeError as exc:
                raise WriteBridgeError(
                    "delegated Frappe identity verification failed"
                ) from exc"""
new = """            from ewcp.erp_delegation import (
                DelegatedErpRedirectDenied,
                current_delegated_erp_context,
                verify_delegated_erp_identity,
            )

            context = current_delegated_erp_context()
            if context is None or not context.access_token:
                raise WriteBridgeError(
                    "delegated Frappe identity is not available in this request"
                )
            scheme = "token" if context.auth_kind == "frappe_api_key" else "Bearer"
            headers["Authorization"] = f"{scheme} {context.access_token}"
            try:
                verify_delegated_erp_identity(
                    self._http,
                    base_url=self.base_url,
                    context=context,
                    headers=headers,
                )
            except DelegatedErpRedirectDenied:
                raise
            except RuntimeError as exc:
                raise WriteBridgeError(
                    "delegated Frappe identity verification failed"
                ) from exc"""
assert old in s, "writes delegated block not found"
s = s.replace(old, new)
old = """        try:
            return self._http.request(
                method,
                path,
                headers=headers,
                **kwargs,
            )"""
new = """        try:
            kwargs.pop("follow_redirects", None)
            resp = self._http.request(
                method,
                path,
                headers=headers,
                follow_redirects=False,
                **kwargs,
            )
            if 300 <= resp.status_code < 400:
                from ewcp.erp_delegation import DelegatedErpRedirectDenied

                raise DelegatedErpRedirectDenied(
                    "delegated ERP write was redirected"
                )
            return resp"""
assert old in s, "writes request return not found"
s = s.replace(old, new)
old = """        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url.rstrip("/"))
        self.base_url = base_url.rstrip("/")"""
new = """        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url)
        self.base_url = base_url.rstrip("/")"""
assert old in s, "writes constructor not found"
s = s.replace(old, new)
import re
s = re.sub(
    r"            if not env\.get\(ENV_BASE_URL\):\n                raise ErpConfigError\((.*?)\)\n            return cls\(\n                env\[ENV_BASE_URL\],  # type: ignore\[index\]\n                delegated_token=delegated\.access_token,\n                http=http,\n            \)",
    lambda m: ('            base = context.request_base or env.get(ENV_BASE_URL)\n'
               '            if not base:\n'
               '                raise ErpConfigError(%s)\n'
               '            return cls(\n'
               '                base,  # type: ignore[arg-type]\n'
               '                delegated_token=delegated.access_token,\n'
               '                http=http,\n'
               '            )' % m.group(1)),
    s, count=1)
assert "request_base or env.get" in s, "writes from_env not patched"
open(p, "w", encoding="utf-8").write(s)

# --- erp_reads: raw-base constructor + snapshot base ---
p = "src/ewcp/outcomes/erp_reads/client.py"; s = open(p, encoding="utf-8").read()
old = """        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url.rstrip("/"))
        self.base_url = base_url.rstrip("/")"""
new = """        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url)
        self.base_url = base_url.rstrip("/")"""
assert old in s, "reads constructor not found"
s = s.replace(old, new)
s = re.sub(
    r"            if not env\.get\(ENV_BASE_URL\):\n                raise ErpConfigError\((.*?)\)\n            return cls\(\n                env\[ENV_BASE_URL\],  # type: ignore\[index\]\n                delegated_token=delegated\.access_token,\n                http=http,\n            \)",
    lambda m: ('            base = context.request_base or env.get(ENV_BASE_URL)\n'
               '            if not base:\n'
               '                raise ErpConfigError(%s)\n'
               '            return cls(\n'
               '                base,  # type: ignore[arg-type]\n'
               '                delegated_token=delegated.access_token,\n'
               '                http=http,\n'
               '            )' % m.group(1)),
    s, count=1)
assert "request_base or env.get" in s, "reads from_env not patched"
open(p, "w", encoding="utf-8").write(s)

# --- app.py: request_base at all delegated_erp_call sites ---
p = "src/ewcp/api/app.py"; s = open(p, encoding="utf-8").read()
old = """                call_scope = delegated_erp_call(
                auth_kind=_delegated_accept.auth_kind,
                material=delegated_erp_token,
                site=_delegated_accept.site,"""
new = """                call_scope = delegated_erp_call(
                auth_kind=_delegated_accept.auth_kind,
                material=delegated_erp_token,
                site=_delegated_accept.site,
                request_base=getattr(
                    getattr(app.state, "delegated_erp_site_config", None),
                    "base",
                    None,
                ),"""
assert old in s
s = s.replace(old, new)
old = """                with delegated_erp_call(
                    auth_kind=_delegated_accept.auth_kind,
                    material=delegated_erp_token,
                    site=_delegated_accept.site,"""
new = """                with delegated_erp_call(
                    auth_kind=_delegated_accept.auth_kind,
                    material=delegated_erp_token,
                    site=_delegated_accept.site,
                    request_base=getattr(
                        getattr(app.state, "delegated_erp_site_config", None),
                        "base",
                        None,
                    ),"""
assert old in s
n = s.count(old); s = s.replace(old, new); print("write callsites patched:", n)
open(p, "w", encoding="utf-8").write(s)

# test file: drop dead code
p = "tests/test_w2_typed_k_v4.py"; s = open(p, encoding="utf-8").read()
i = s.find('    client = ErpClient.from_env(env, http=httpx.Client(')
j = s.find('    # delegated mode requires the context; build inside the call')
if i > 0 and j > i:
    s = s[:i] + s[j:]
open(p, "w", encoding="utf-8").write(s)

for f in ("src/ewcp/erp_delegation.py", "src/ewcp/outcomes/erp_writes/client.py",
          "src/ewcp/outcomes/erp_reads/client.py", "src/ewcp/api/app.py",
          "tests/test_w2_typed_k_v4.py"):
    ast.parse(open(f, encoding="utf-8").read())
print("all patched")
