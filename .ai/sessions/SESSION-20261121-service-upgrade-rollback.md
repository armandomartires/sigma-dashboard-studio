# Session: Windows / WSL supervised runtime recovery

User explicitly authorized autonomous upgrade/rollback checks while preserving
and restoring the installed Windows service and dashboards. Branched from merged
!3; tested its clean application packages. Added guarded native SCM/systemd
rehearsal tools, a shared unconditional restoration sequence and regression tests.

Windows first trial exposed protected copied-directory DACLs; recovered original
output before diagnosing/fixing recursive dedicated SID grants in the rehearsal.
The complete retry passed previous/candidate/restart/rollback/rejected-start/
recovery phases on both physical panels. Final audit matched registration and
private bytes against both offline backups, with fresh panel writes and one
connected paired agent. WSL isolated systemd phases passed with retained fixture
draft/pushed state; original Linux service/data stayed stopped/disabled/intact.

Full Windows: 641 pass, 4 skip. Focused Linux: 72 pass, 1 Windows-only skip.
Restoration mutation: 6 expected failures, then 9 passing restored tests.
See [evidence](../reviews/S006-service-upgrade-rollback.md) for exact scope and
remaining clean-installer, physical Linux and native Mac release gates. No runtime
was promoted into the normal Windows installation; private evidence is retained
locally and excluded from Git. This follow-up is a distinct reviewable unit of
the still-open S006.T003 task; merged commits are not rewritten.
