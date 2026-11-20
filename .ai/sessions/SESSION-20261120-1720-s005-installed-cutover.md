# SESSION-20261120-1720 — S005 installed cutover

- Date: 2026-11-20 (Europe/Paris).
- Agent/model: Codex desktop.
- Objective: Deploy S005, qualify both attached AX206s under LocalService, and make Browser Studio the default launcher.
- Context consulted: S005 checkpoint, service lifecycle, existing runtime and assignment owner, current desktop sign-in registration.
- Tasks worked on: S005.T005.
- Decisions: Swap only the runtime and retain rollback copies. Keep the service startup policy at Manual. Publish the port and process ID in a local-user read-only directory and disable the checkout's desktop sign-in entry.
- Commands and validations: Both installed startups delivered consecutive frames on ports 8.1 and 8.4 under LocalService. Target previews, saved canvases and one fresh paired host were available. Retained configuration and assignments matched hashes. A normal-user launcher opened the published address, and the access file remained protected. See the task brief for test results.
- Problems: Windows reported a zero listener process ID in the TCP table. The launcher uses the service-written discovery record and checks its process against SCM.
- Commit/push: Record the cutover as S005.T005 on the existing S005 branch.
- Next action: Keep the current Manual service policy and retain rollback evidence.
