"""Pipeline path resources must satisfy the gateway grammar on any host OS.

Each outcome pack declares step scopes via a local `_res(Path) -> str`
helper. `str(Path)` emits `\\` separators on Windows, which the gateway's
canonical resource grammar rejects — every `requires=(verb, _res(path))`
step then denied. `_res` must emit the POSIX form so the declared scope
and the checked resource are grammar-legal on Windows and POSIX alike.
"""

import time
from pathlib import PurePosixPath, PureWindowsPath

import pytest

from ewcp.kernel.gateway import CapabilityGateway, _canonical_resource

_RES_MODULES = (
    "ewcp.outcomes.congno_doi_chieu.pipeline",
    "ewcp.outcomes.dossier_check.pipeline",
    "ewcp.outcomes.erp_reads.pipeline",
    "ewcp.outcomes.invoice_recon.pipeline",
    "ewcp.outcomes.three_way_match.pipeline",
)


@pytest.fixture(params=_RES_MODULES, ids=lambda m: m.split(".")[-2])
def res_fn(request):
    import importlib

    return importlib.import_module(request.param)._res


def test_res_posix_path_is_canonical(res_fn):
    resource = res_fn(PurePosixPath("/tmp/run-42/out"))
    assert _canonical_resource(resource) == "tmp/run-42/out"


def test_res_windows_path_is_canonical(res_fn):
    resource = res_fn(PureWindowsPath(r"E:\runs\run-42\out"))
    assert "\\" not in resource
    assert _canonical_resource(resource) == "E:/runs/run-42/out"


def test_res_relative_path_is_canonical(res_fn):
    resource = res_fn(PurePosixPath("out/report"))
    assert _canonical_resource(resource) == "out/report"


def test_res_scope_round_trips_through_gateway(res_fn):
    """The executor mints a grant from step.requires and checks the same
    string — minted scope and requested resource must match exactly."""
    resource = res_fn(PureWindowsPath(r"E:\runs\run-42\out"))
    from ewcp.kernel.gateway import CapabilityGrant

    grant = CapabilityGrant(
        scopes=frozenset({("write", resource)}), expires_at=time.time() + 60
    )
    assert CapabilityGateway().check(grant, "write", resource) == resource
