"""DataEgressPolicy — per-tenant quyết định data có được rời runtime
tới model API không (Q38, M-EA5 item 1).

Q38 đã chốt: tenant thật mặc định refuse-egress trên data classified
sensitive; demo-tenant được phép (Q5-amend-2) vì lane demo chỉ chạy
fixture ẩn danh. Vậy policy = classification per tenant:

- tenant trong ``classifications`` lấy classification của nó;
- tenant không khai báo → ``sensitive`` (fail-closed);
- ``sensitive`` → refuse: call trả phí qua model API bị deny trước khi
  bất kỳ message/tool-output nào rời runtime;
- ``non_sensitive`` → allow.

``DataEgressPolicy.from_env()`` đọc ``EWCP_TENANT_DATA_CLASS`` dạng
``tenant:class,tenant2:class2`` — cùng shape với ``EWCP_TENANT_KEYS``
và cũng chỉ có nghĩa khi tenant đã được xác thực. ``BUILTIN_ALLOW``
giữ ``demo``/``default`` non-sensitive ở mọi deploy (dev seam
Q5-amend-2); override bằng env map nếu deploy muốn siết cả demo.

Xem `docs/brain/04_TRAPS.md` — classification là quyết định của
tenant-owner (config), không phải classifier chạy trên nội dung.
"""

from __future__ import annotations

from ewcp.kernel.errors import KernelError

NON_SENSITIVE = "non_sensitive"
SENSITIVE = "sensitive"

KNOWN_CLASSES = frozenset({NON_SENSITIVE, SENSITIVE})

# dev/demo lanes: dữ liệu qua các tenant này là fixture ẩn danh theo
# AGENTS.md, nên egress được phép mà không cần config (Q5-amend-2)
BUILTIN_ALLOW = frozenset({"demo", "default"})


class EgressDenied(KernelError):
    """Tenant classified sensitive — model call bị deny tại broker
    trước khi payload rời runtime."""


class DataEgressPolicy:
    """Static per-tenant egress decision. Stateless + thread-safe."""

    def __init__(self, classifications: dict[str, str] | None = None) -> None:
        classes = dict(classifications or {})
        bad = {k: v for k, v in classes.items() if v not in KNOWN_CLASSES}
        if bad:
            raise KernelError(
                f"unknown data classifications: {sorted(bad.values())}"
            )
        self._classes = classes

    @classmethod
    def from_env(cls, env: dict) -> "DataEgressPolicy":
        """Build từ env map; ``EWCP_TENANT_DATA_CLASS`` dạng
        ``tenant:class,...`` — entry không khai báo class → sensitive."""
        classes: dict[str, str] = {}
        for entry in env.get("EWCP_TENANT_DATA_CLASS", "").split(","):
            entry = entry.strip()
            if not entry:
                continue
            tenant, sep, klass = entry.partition("=")
            tenant, klass = tenant.strip(), klass.strip()
            if not sep or not tenant:
                raise KernelError(
                    "EWCP_TENANT_DATA_CLASS entries must be"
                    " 'tenant=class'"
                )
            if klass not in KNOWN_CLASSES:
                raise KernelError(
                    f"EWCP_TENANT_DATA_CLASS: unknown class {klass!r}"
                    f" for tenant {tenant!r}"
                )
            classes[tenant] = klass
        return cls(classes)

    def classification(self, tenant_id: str | None) -> str:
        """Classification hiệu lực của tenant — fail-closed: không khai
        báo và không nằm trong BUILTIN_ALLOW → sensitive."""
        if tenant_id in BUILTIN_ALLOW:
            return self._classes.get(tenant_id, NON_SENSITIVE)
        return self._classes.get(tenant_id or "", SENSITIVE)

    def allows(self, tenant_id: str | None) -> bool:
        return self.classification(tenant_id) == NON_SENSITIVE

    def check(self, tenant_id: str | None) -> None:
        """Raise EgressDenied khi tenant không được phép gửi data tới
        model API."""
        if not self.allows(tenant_id):
            raise EgressDenied(
                f"egress refused: tenant {tenant_id!r} classified"
                f" {self.classification(tenant_id)!r} — data must not"
                " leave the runtime (Q38)"
            )
