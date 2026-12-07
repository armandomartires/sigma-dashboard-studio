# Paired agents: enrollment and revocation

Protocol 1 adds authenticated agent connections, native telemetry and revisioned
frame delivery to the qualified Windows service. Telemetry and output permissions
are negotiated independently; a connection without features grants presence only.
Existing local source/display references and installation UUIDs remain intact.
Hostnames are display labels and may be identical.

## Enable the encrypted endpoint

Pairing is disabled by default. Stop the service, provision a PEM server
certificate and private key in a protected installation directory, and add
this optional object to the service's `config/service.json`:

```json
"pairing": {
  "host": "0.0.0.0",
  "port": 8766,
  "certificate": "C:/ProgramData/SigmaRecon/AX206 Dashboard/config/agent-cert.pem",
  "key": "C:/ProgramData/SigmaRecon/AX206 Dashboard/config/agent.key.pem"
}
```

The certificate must be valid for the DNS name or IP address agents use. Supply
the trusted PEM certificate/CA out of band, including for self-signed installs.
Grant the service SID read access to the key, with no ordinary-user access.
Allow the chosen port in the host firewall for the intended agent network.
Restart the service with the updated package. `service-verification.json`
reports `pairing.state` and its port. An invalid TLS configuration reports
pairing unavailable while local scheduled output continues. Browser Studio
remains on IPv4 loopback and retains its own authentication and Origin checks.

TLS uses Python's server/client contexts with a TLS 1.2 minimum. Clients verify
the configured trust chain, certificate validity and hostname before sending
credentials. There is no insecure TLS option. See the
[Python TLS documentation](https://docs.python.org/3/library/ssl.html).

## Enroll an agent

Use the elevated service manager from the updated package. Replace the example
hostname with the name on the certificate:

```powershell
python -m ax206_dashboard.service_manage agent-invite --endpoint https://engine.example:8766 --ca C:/secure/agent-cert.pem --invitation-directory C:/secure/new-agent-invitation
```

The manager authenticates to the running loopback operator endpoint. It writes
`invitation.json` in a new private directory. Transfer it through a trusted
channel to the intended agent. It contains the engine UUID, HTTPS origin,
trusted PEM and a single-use enrollment secret valid for five minutes. The
engine forgets outstanding invitations on restart. Expired or consumed
invitations cannot pair another identity.

On the agent machine, with the package and its dependencies installed:

```powershell
python -m ax206_dashboard.agent_manage pair --installation C:/agent-state --invitation C:/secure/invitation.json
python -m ax206_dashboard.agent_manage connect --installation C:/agent-state
```

The same commands work with native paths on other Python hosts. This is a
foreground connection client, not Linux service packaging or a Linux metrics
provider. `connect --once` authenticates once and exits for diagnostics. Add `--telemetry`
to publish basic native CPU, memory, hostname and uptime readings. Add `--output`
to own local AX206 panels and receive frames; both flags may be used together.
Output takes the same machine-wide Windows USB lock as Studio and the service.
Delete the invitation copy after enrollment. Do not copy an installation's
`agent-identity.json` onto another agent; separate installations get separate
UUIDs, even with the same hostname.

The agent creates `pairing/credential.json` in its installation. It contains a
random 256-bit credential, identity, engine UUID, origin and trust certificate;
it never contains the invitation. The directory is owner-only on POSIX; on
Windows it grants the current account, Administrators and SYSTEM access; under
the Windows service it grants the dedicated service SID instead of LocalService.
ACL setup errors fail closed. Existing explicit grants on the credential directory
and known state files are replaced with the restricted DACL. An inherited Owner
Rights entry limits implicit shared-account ownership to reading permissions;
the dedicated service SID, Administrators and SYSTEM retain their explicit
rights. Concurrent pairing
uses exclusive credential creation and cannot replace a winning credential. The service's corresponding registry stores
credential hashes, labels and revocations in its protected state `pairing/`
directory. It does not persist connection tokens. Keep these directories out of
source control and ordinary library exports.

Credentials are saved before sending enrollment so a lost response does not
lose an accepted secret. If enrollment was accepted, `connect` recovers it. If
it was rejected, remove the local credential file deliberately and issue a new
invitation before retrying `pair`. An existing credential is never overwritten.

## Inspect, revoke and recover

```powershell
python -m ax206_dashboard.service_manage agents
python -m ax206_dashboard.service_manage agent-revoke --agent-id AGENT-UUID
```

Revocation is durable before success is reported. It rejects the current
session's next heartbeat and all later reconnects, without affecting another
agent. Lost credentials require operator revocation and a new invitation;
re-pairing a revoked UUID replaces its credential. Certificate replacement
requires explicit trust reprovisioning on agents.

Connection sessions expire after 90 seconds without a heartbeat. The client
sends a heartbeat every 20 seconds and retries network failures after five
seconds. Authentication, TLS trust and revocation failures exit visibly. A successful new
connection fences the previous session for that UUID. Engine restart forgets
all sessions; agents reconnect using durable credentials. Presence is bounded
by this timeout; source freshness and successful driver writes have separate states.

## Authority and protocol limits

The encrypted listener accepts POST `/agent/v1/enroll`, `/connect`, `/heartbeat`,
`/samples`, `/outputs`, `/frame-poll`, `/frame-claim` and `/frame-result`. Connect
negotiates an explicit list of versions containing 1. Its optional `features` list
requests `telemetry` and/or `output` permissions for that session. Agent credentials and session tokens cannot administer
the engine, issue invitations, revoke agents, invoke Push/Stop, or unlock
Studio. Browser-origin requests are rejected by the agent endpoint.

The authenticated loopback operator API adds GET `/api/v1/agents`, POST
`/api/v1/agent-invitations` (`expires_in`, default 300, maximum 600), and POST
`/api/v1/agent-revoke` (`agent_id`). It returns `pairing_disabled` when the TLS
listener is absent. These operations use the running authority under a lock;
management never writes a second copy of its registry.

Control requests/responses are bounded at 8 KiB; sample requests at 64 KiB and
frame-poll responses at 1.5 MB, with eight concurrent TLS workers,
five-second socket timeouts, 32 outstanding invitations and 256 known agents.
TLS handshakes execute in workers and cannot block the listener accept loop.
Neither HTTP endpoint logs credentials. The fake-host TLS tests require an
OpenSSL executable to create temporary certificates; the production runtime
does not depend on that executable.


## Remote sources and mixed dashboards

The native telemetry client runs without Pillow, PyUSB or desktop libraries.
Use the same checkout on Windows or Linux and a separate native installation
state directory for each agent. CPU load, RAM usage/capacity, hostname and OS
uptime use the existing native sampler; more hardware inventory is deferred.

A sample carries a boot UUID, increasing sequence, timezone-aware observation
time and at most 128 source records. Each source declares plugin/source identity,
label, units, availability, text value and optional finite numeric value. The
engine supplies the authenticated agent identity, never a claimed source owner.
Observation times must be no more than ten seconds old or thirty seconds ahead;
keep host clocks synchronized. Receiver monotonic time defines freshness.

Duplicates and late sequences do not replace data. A restart, sequence gap,
four-second sample outage, unavailable reading or changed unit clears the
60-sample numeric history. Missing sources disappear from inventory and their
saved widget bindings become unavailable. Revocation immediately discards the
agent's readings. A valid zero remains valid.

Canvases, templates, sessions and nested compounds accept optional version-1
`source_ref` and `secondary_source_ref` objects, each containing `agent_id`,
`plugin_id` and `source_id`. Qualified references survive saves and legacy
library export. Existing unqualified bindings still select the local feed.
The shared renderer resolves remote references after local refresh; an absent
remote source cannot fall back to a similarly named local metric. Secondary
lines may select a different host. Remote percentage graphs retain a 0–100 scale.

Studio lists paired host presence, exposes Source host/Source filters and shows
host identity alongside readings. Saved mixed-host designs can be previewed and
pushed to local or remote panels. Browser authoring of those bindings remains
S005 work; qualified files can already be loaded by the library.

## Remote outputs and reconnects

An output agent advertises up to sixteen connected panels, each with its
agent-qualified driver-local key, width, height and `rgb565-be` format. The
transport supports bounded other dimensions; current AX206 rendering and the
native output worker require 480×320. Changed dimensions/format for an existing
key are rejected and require explicit rebinding. Retained remote identities
remain in protected `pairing/outputs.json` while a panel is unplugged.

Remote display references contain the actual agent UUID, driver and local key.
Internal saved panel keys encode all three, so identical USB paths on different
hosts do not collide. Preview targets include agent and driver; legacy requests
without an agent select only a local panel.

The engine keeps one pending frame per output and a current assignment revision.
Frames never wait behind another panel. The agent polls each panel independently,
claims the current frame immediately before writing, and reports success only
after its driver call returns. The engine publishes last-write success only when
that result belongs to the current frame/session. A slow write skips scheduler
ticks. An unacknowledged frame expires after eight seconds and can be retried on
the normal five-second discovery cadence. No obsolete frame is retained for replay.

Stop or replacement synchronously invalidates pending frames and claims.
Reconnection fences the old session, discards its queue, rediscovers outputs and
reconciles the current durable assignment. A stopped output receives no frame.
A transaction already claimed and underway may finish; its late result cannot
reactivate or confirm a newer assignment. Local and remote Mosaic slices use the
same revision fence, and stale Mosaic results cannot fail a newer revision.

Shutdown closes the authority before late requests can enroll or reconnect.
The foreground agent retries interrupted HTTP exchanges and temporary server
errors while keeping authentication, protocol and TLS trust failures visible.

## Workstation qualification

The reproducible helper `tools/qualify_paired_agents.py` starts a separate engine
with private temporary state and a WSL2 telemetry agent. It leaves the normal
library unchanged and revokes its test agent on exit:

```powershell
python tools/qualify_paired_agents.py --distro AlmaLinux-10 --gateway WINDOWS-WSL-GATEWAY --output .ai/tmp/unique-qualification
```

The default uses fake panels. `--hardware` explicitly uses the saved panels from
this working directory under the regular output lock, then stops updates and
releases USB. The helper writes a report and keeps all generated credentials
inside private directories. It never installs services or changes firewall rules.
Use the Windows host gateway for WSL NAT, or localhost where mirrored networking
supports it; see [Microsoft's WSL networking guide](https://learn.microsoft.com/en-us/windows/wsl/networking).

AlmaLinux 10 under WSL2 is qualified for telemetry in this workstation rehearsal.
WSL2 runs a Linux kernel, but the demonstration shares physical hardware with
Windows; see [Microsoft's version comparison](https://learn.microsoft.com/en-us/windows/wsl/compare-versions).
A second physical host and direct Linux USB remain unqualified. Per-sprint
observations and measured limits belong to the S004 review in `.ai/reviews/`.

## Pair WSL with an installed service

For an existing service, run the administrator helper from the repository:

```powershell
.\.venv\Scripts\python.exe tools\pair_wsl_service.py --distro AlmaLinux-10 --gateway WINDOWS-WSL-GATEWAY --report .ai/tmp/installed-pairing/report.json --verify-recovery
```

The helper provisions a one-year certificate if pairing is not configured,
grants its private directory to the dedicated service SID for reading, binds
the listener to the supplied Windows WSL gateway address and restarts the
service. It creates an inbound firewall allowance for that gateway, pairing
port, installed Python program and the current WSL peer address only. A retained
rule with a different scope is rejected for review rather than widened.

Enrollment and Push go through the running service's authorized loopback API.
The helper retains pre-change configuration and any replaced same-name canvas
in its private evidence directory. A never-accepted Linux credential is backed
up before retrying enrollment; credentials for a different engine are refused.

The persistent Linux state is `~/.local/state/ax206-dashboard`, with the client
PID in `agent.pid` and output in `agent.log`. The agent remains running after
setup. It uses the repository checkout as its code source. This does not install
a Linux boot service: WSL/distro startup packaging remains S006 work.

The saved **Windows + Linux** canvas contains CPU and RAM widgets for both
agent identities and is pushed to the two calibrated workstation panels.
`--verify-recovery` pauses and resumes only the verified agent PID, checks stale
data and continued panel writes, then restarts the Windows service and verifies
restored assignments and Linux readings. Evidence contains no credentials.
Successful setup leaves both dashboards updating. The service restart expires
browser sessions; unlock Studio again using its unchanged access code.

If the WSL gateway or peer address changes, review the saved binding,
certificate, agent endpoint and narrowly scoped firewall rule before reusing
the setup. Keep the agent's state on the native Linux filesystem so POSIX
credential permissions remain meaningful.

### Workstation sign-in startup

The **AX206 AlmaLinux Telemetry** Windows scheduled task starts the
workstation's existing telemetry-only peer under the Windows account that
owns `AlmaLinux-10`. It launches 15 seconds after that account signs in and
supervises the foreground WSL publisher. A non-interactive boot task was
tried on this workstation and did not publish telemetry.

The task uses a copy of the publisher on the native Linux filesystem.
Its runtime and credentials are under
`~/.local/state/ax206-dashboard-studio-telemetry`. The current task and
pairing retain the source identity used by **LINUX CPU** and **LINUX RAM**
in the saved **Windows + Linux** canvas. Startup preserves Windows
service assignments.

An on-demand run of the registered sign-in task confirmed fresh CPU and RAM
reports and continuing output on both AX206 ports. A Windows reboot and
sign-in cycle was outside that verification.
