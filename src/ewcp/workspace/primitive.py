"""Workspace facade — the deer-flow user-data layout the kernel
operates on (spec 005 §3).

Canonical root:
  {base}/users/ewcp-{tenant}/threads/ewcp-{workrun}/user-data/

    ws/                       ← agent workspace (cwd)
      ewcp/
        catalog.json          ← capability index (kernel-written)
        capabilities/*.md     ← lazy detail docs
        state.json            ← TaskState (agent-written)
        checkpoints/<seq>.json
        contract.json         ← approved AcceptanceContract (kernel-written)
        outbox/<NNN>-<type>.json
        outbox/done/
        inbox/<id>.json       ← kernel→model signals
        plan_prompt.md
    uploads/                  ← staged input files
    outputs/                  ← agent writes deliverables here

Confinement: `resolve()` canonicalizes (Path.resolve — collapses `..`,
follows symlinks) then requires the result to stay `under` the declared
root. Escapes are KernelError, not clipped paths.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from ewcp.foundation.outbox import Envelope, OutboxError, parse_envelope
from ewcp.kernel.errors import KernelError
from ewcp.kernel.models import Deliverable
from ewcp.kernel.taskstate import TaskState

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _slugify(stem: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return slug or "file"


@dataclass(frozen=True)
class Workspace:
    """Filesystem-backed per-run workspace — identity rooted at the
    deer-flow user-data dir for `ewcp-{tenant}/ewcp-{workrun}`."""

    root: Path  # .../user-data/
    task_id: str
    workrun_id: str

    @classmethod
    def for_run(
        cls, base: Path, tenant_id: str, workrun_id: str, task_id: str
    ) -> "Workspace":
        if not workrun_id:
            raise KernelError("workspace requires a workrun_id")
        root = (
            Path(base)
            / "users"
            / f"ewcp-{tenant_id}"
            / "threads"
            / f"ewcp-{workrun_id}"
            / "user-data"
        )
        return cls(root=root, task_id=task_id, workrun_id=workrun_id)

    # ---- layout ---------------------------------------------------

    @property
    def ws(self) -> Path:
        return self.root / "workspace"

    @property
    def ewcp(self) -> Path:
        return self.ws / "ewcp"

    @property
    def capabilities_dir(self) -> Path:
        return self.ewcp / "capabilities"

    @property
    def catalog_path(self) -> Path:
        return self.ewcp / "catalog.json"

    @property
    def state_path(self) -> Path:
        return self.ewcp / "state.json"

    @property
    def contract_path(self) -> Path:
        return self.ewcp / "contract.json"

    @property
    def checkpoints_dir(self) -> Path:
        return self.ewcp / "checkpoints"

    @property
    def outbox(self) -> Path:
        return self.ewcp / "outbox"

    @property
    def outbox_done(self) -> Path:
        return self.outbox / "done"

    @property
    def inbox(self) -> Path:
        return self.ewcp / "inbox"

    @property
    def uploads(self) -> Path:
        return self.root / "uploads"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    @property
    def inputs_manifest_path(self) -> Path:
        return self.ewcp / ".inputs.json"

    def ensure(self) -> None:
        for d in (
            self.ws,
            self.ewcp,
            self.capabilities_dir,
            self.checkpoints_dir,
            self.outbox_done,
            self.inbox,
            self.uploads,
            self.outputs,
        ):
            d.mkdir(parents=True, exist_ok=True)

    # ---- confinement ----------------------------------------------

    def resolve(self, rel: str, *, under: Path) -> Path:
        """Resolve `rel` inside `under`; KernelError on escape."""
        p = (Path(under) / rel).resolve()
        if not p.is_relative_to(Path(under).resolve()):
            raise KernelError(f"path escapes workspace: {rel!r}")
        return p

    # ---- inputs / outputs ------------------------------------------

    def stage_inputs(self, input_dir: Path) -> list[str]:
        """Copy kernel input staging → uploads/, idempotent per content.

        `.inputs.json` maps relname → sha256; a file is (re)staged only
        when its hash differs — resume-safe, duplicate uploads merge.
        Returns the relnames staged this call.
        """
        input_dir = Path(input_dir)
        manifest: dict[str, str] = {}
        if self.inputs_manifest_path.exists():
            try:
                manifest = json.loads(
                    self.inputs_manifest_path.read_text()
                )
            except ValueError:
                manifest = {}
        staged: list[str] = []
        if input_dir.is_dir():
            for src in sorted(input_dir.rglob("*")):
                if not src.is_file():
                    continue
                rel = str(src.relative_to(input_dir))
                digest = hashlib.sha256(src.read_bytes()).hexdigest()
                if manifest.get(rel) == digest:
                    continue
                dst = self.resolve(rel, under=self.uploads)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                manifest[rel] = digest
                staged.append(rel)
        if staged or self.inputs_manifest_path.exists():
            self.inputs_manifest_path.write_text(json.dumps(manifest))
        return staged

    def harvest_outputs(
        self,
        declared: list[dict],
        out_dir: Path,
        *,
        seq: int = 1,
    ) -> list[Deliverable]:
        """Copy declared deliverables from outputs/ → out_dir with
        sha256 evidence. `deliverable_id = {slug}-a{seq}`; the approved
        contract.json is auto-added as kind="contract"."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        seen: dict[str, int] = {}
        dels: list[Deliverable] = []

        def _slug_id(name: str) -> str:
            slug = _slugify(Path(name).stem)
            n = seen.get(slug, 0) + 1
            seen[slug] = n
            return f"{slug}-a{seq}" if n == 1 else f"{slug}-{n}-a{seq}"

        for item in declared:
            if not isinstance(item, dict):
                raise KernelError("deliverables entries must be objects")
            rel = item.get("path")
            if not isinstance(rel, str) or not rel:
                raise KernelError("deliverables entries need a path")
            # model may write "outputs/x" or bare "x" — confine to outputs
            rel_norm = rel[len("outputs/"):] if rel.startswith("outputs/") else rel
            src = self.resolve(rel_norm, under=self.outputs)
            if not src.is_file():
                raise KernelError(f"declared deliverable missing: {rel!r}")
            dst = out_dir / src.name
            shutil.copyfile(src, dst)
            dels.append(
                Deliverable(
                    deliverable_id=_slug_id(src.name),
                    sha256=hashlib.sha256(dst.read_bytes()).hexdigest(),
                    kind=str(item.get("kind") or "other"),
                    uri=str(dst),
                )
            )
        if self.contract_path.exists():
            dst = out_dir / "contract.json"
            shutil.copyfile(self.contract_path, dst)
            dels.append(
                Deliverable(
                    deliverable_id=_slug_id("contract.json"),
                    sha256=hashlib.sha256(dst.read_bytes()).hexdigest(),
                    kind="contract",
                    uri=str(dst),
                )
            )
        return dels

    # ---- outbox / inbox --------------------------------------------

    def drain_outbox(self) -> tuple[list[Envelope], list[dict]]:
        """FIFO drain: parse → collect; malformed → inbox error + reject
        record; every file moves to outbox/done/ (audit trail)."""
        envelopes: list[Envelope] = []
        rejects: list[dict] = []
        for p in sorted(self.outbox.glob("*.json")):
            if not p.is_file():
                continue
            try:
                env = parse_envelope(p.read_bytes(), p)
                envelopes.append(env)
            except OutboxError as exc:
                rejects.append({"path": p.name, "reason": str(exc)})
                try:
                    self.write_inbox(p.stem, {"error": str(exc)})
                except KernelError:
                    pass  # poisoned name — the reject record still lands
            shutil.move(str(p), str(self.outbox_done / p.name))
        return envelopes, rejects

    def write_inbox(self, inbox_id: str, payload: dict) -> Path:
        """Kernel→model signal file. id must be a safe filename."""
        if not _SAFE_ID.match(inbox_id):
            raise KernelError(f"unsafe inbox id: {inbox_id!r}")
        p = self.inbox / f"{inbox_id}.json"
        p.write_text(json.dumps(payload, ensure_ascii=False))
        return p

    # ---- state / contract -------------------------------------------

    def read_state(self) -> TaskState:
        """Parse ewcp/state.json — corrupt reads as empty + warning."""
        try:
            raw = self.state_path.read_bytes()
        except OSError:
            return TaskState()
        return TaskState.from_json(raw)

    def checkpoint(self, seq: int) -> None:
        """Snapshot state.json → checkpoints/<seq>.json (no-op if absent)."""
        if not self.state_path.exists():
            return
        shutil.copyfile(
            self.state_path, self.checkpoints_dir / f"{seq}.json"
        )

    def write_contract(self, contract) -> None:
        """Persist the approved contract next to state — the model's
        ground truth for what the run must satisfy."""
        self.contract_path.write_text(
            json.dumps(contract.to_dict(), ensure_ascii=False, indent=2)
        )
        os.chmod(self.contract_path, 0o644)
