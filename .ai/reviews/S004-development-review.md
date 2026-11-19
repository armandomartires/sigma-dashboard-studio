# S004 development review

**Date**: 2026-11-19
**Sprint completed**: None; S004 workstation implementation is ready for review.

## State of the project

T001 review findings are fixed. T002 telemetry, T003 frame routing and T004
browser selection and workstation qualification are implemented. See the
[active plan](../20.PLAN.md). Changes remain atop the uncommitted S002/S003 baseline.

## What changed this sprint

[Roadmap](../30.ROADMAP.md): paired hosts now supply independently qualified
sources and outputs through authenticated, separately authorized TLS sessions.

[T001 pairing](../tasks/S004.T001_PairAndRevoke.md), [T002 telemetry](../tasks/S004.T002_RemoteTelemetry.md), [T003 output](../tasks/S004.T003_RemoteOutput.md), [T004 qualification](../tasks/S004.T004_TwoHostQualification.md).

Review findings resolved:

| Priority | Finding | Resolution and evidence |
|---|---|---|
| P1 | Concurrent pair attempts could replace the accepted credential. | Exclusive atomic creation; synchronized two-caller regression passes. |
| P1 | Existing explicit Windows grants survived directory protection. | Exact protected DACLs replace grants on the directory and known state files; native Everyone-grant regression passes. |
| P2 | A malformed registry UUID escaped the service's optional-listener fallback. | Persisted identity errors become configuration errors; invalid-registry regression passes. |
| P2 | Late requests could enroll after listener shutdown. | Closed authority fences sessions and refuses mutations under its lock. |
| P2 | Interrupted HTTP exchanges and temporary server failures stopped reconnects. | Retry transport/5xx failures while surfacing authentication, protocol and TLS failures. |
| P2 | IPv6 localhost fallback added seconds to each IPv4 agent exchange. | Bind the localhost client source to IPv4 while retaining hostname verification; repeat TLS contracts and timings pass. |

Verification:

- Full regression suite: **560 passed** using system Python with the existing
  development dependencies and a short temporary root, avoiding the old
  Windows startup-command path-length issue.
- Latest affected pairing/telemetry/service run: **32 passed** after transport
  and binding fixes. The final telemetry run: **13 passed**, including four
  numeric edge cases and a local plugin-ownership case added after full collection.
- Current corpus: 565 tests, covered by the full run and targeted additions. Negative controls: disabling revocation, accepting old
  frame claims and accepting duplicate samples each failed its regression at
  the expected assertion. Sources were unchanged by those controls.
- The reviewed private Windows runtime builds and its agent command starts.
  JavaScript syntax and diff whitespace checks pass.

Workstation observations:

- Real AlmaLinux 10 / Python 3.12.15 under WSL2 enrolled without Pillow/PyUSB,
  supplied Linux CPU/RAM/hostname/uptime, and drove mixed Windows/Linux CPU
  dashboards on both actual Windows AX206s. Both hosts used the same hostname.
- Physical run: one panel **7 writes / 7.023 s**; both panels **7 writes each /
  7.091 s**. Engine working set was 76,849,152 bytes; peak 81,035,264 bytes.
- Revoking Linux removed its readings while Windows output continued. The
  helper stopped test assignments, released USB and closed its engine.
- Separate WSL telemetry run: **17,361 request JSON bytes / 17 requests** and
  1,845 response JSON bytes. This excludes HTTP/TLS framing.
- Real TLS / fake remote USB: first healthy delivery **0.258 s**, subsequent
  intervals **0.966–1.019 s** while the peer driver was blocked. Six returned
  frames used **2,457,600 base64 bytes**; raw RGB565 is 307,200 bytes per AX206
  frame. Claims/results prove delivery and fences rather than queue acceptance.
- Contracts cover session replacement, newest-only delivery, offline Stop,
  assignment replacement, retained identities and stopped engine restart.

## Open risks / known gaps

- WSL2 shares physical hardware with Windows; independent-machine LAN behavior,
  packet-loss recovery, direct Linux USB and LocalService-token qualification of
  the newly added endpoint remain unclaimed. No service installation or firewall
  rule was changed by this work. The S003 native service evidence remains valid
  for its prior scope.
- Browser binding authoring remains S005. The native publisher intentionally
  exposes a small OS metric set, not full hardware discovery.
- Raw evidence is local/ignored: `.ai/tmp/S004-wsl-hardware/report.json`,
  `.ai/tmp/S004-wsl-bandwidth/report.json`, and the paired-performance report
  below `.ai/tmp/p4-ipv4/`.

## Confidence assessment

Confident: isolated protocol contracts, mixed-host rendering, per-output failure
isolation, Windows physical writes and actual WSL2 telemetry. Untested: the
independent-host/platform cases above. Further review: the combined uncommitted
baseline and S004 changes before commit/release.
