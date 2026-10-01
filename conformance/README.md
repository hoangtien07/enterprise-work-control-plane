# Conformance harness — port policy

Per founder rebuttal (accepted by council): the conformance harness from
`agent-runtime-lab` is **the first thing ported into this repo** — it
serves as *regression*, not as an entry barrier ("≥2 adapters" requirement
removed).

Status: placeholder. Port `agent-runtime-lab@dev:scripts/run_conformance.py`
+ the FakeAdapter suite when the first FOUNDATION_AGENT adapter is pulled
in (gate G4). Until then, `tests/` carries the invariants.
