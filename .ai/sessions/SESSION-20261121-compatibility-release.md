# Session: S006 compatibility and release candidate

User confirmed !2 merged and authorized autonomous T003 work. Created
`codex/s006-compatibility-release` from the refreshed integration head. Added
offline private snapshots/staged restore, strict schema versions, exact headless
dependency pins, candidate provenance/inventories and separate-process historical
build verification. Published the tested matrix and explicit release gates.

Windows/WSL matrices, copied-runtime smokes, regression and mutation checks passed;
see [evidence](../reviews/S006-compatibility-release.md). Production Windows and
legacy WSL output ownership were preserved. No Mac is available; native gates
remain open. No release promotion or destructive installed-service downgrade was
performed. Task remains in progress; its brief owns publication/status notes.
