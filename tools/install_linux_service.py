"""Install a fresh Linux system service. Retain data on uninstall; never auto-enroll."""

import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys


RUNTIME = Path('/opt/ax206-dashboard')
DATA = Path('/var/lib/ax206-dashboard')
NAME = 'ax206-dashboard'
UNIT = Path('/etc/systemd/system/ax206-dashboard.service')
RULE = Path('/etc/udev/rules.d/70-ax206-dashboard.rules')
TMPFILES = Path('/etc/tmpfiles.d/ax206-dashboard.conf')


def command(*args):
    subprocess.run(args, check=True)


def protect_runtime(root):
    """Normalize imported modes without following virtualenv interpreter links."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError('The runtime must be a real directory.')
    for path in (root, *root.rglob('*')):
        mode = path.lstat().st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            raise ValueError('The runtime contains an unsupported special file.')
        os.chown(path, 0, 0, follow_symlinks=False)
        if not stat.S_ISLNK(mode):
            path.chmod(0o755 if stat.S_ISDIR(mode) or mode & 0o111 else 0o644)


def install(bundle, role, agent_output=False):
    for executable in ('useradd', 'systemctl', 'systemd-tmpfiles', 'udevadm'):
        if shutil.which(executable) is None:
            raise ValueError(f'Install the Linux prerequisite first: {executable}.')
    if RUNTIME.exists() or DATA.exists() or UNIT.exists() or RULE.exists() or TMPFILES.exists():
        raise ValueError('An installation or retained data already exists; back it up and follow the upgrade guide.')
    try:
        pwd.getpwnam(NAME)
    except KeyError:
        command('useradd', '--system', '--user-group', '--home-dir', str(DATA), '--shell', '/usr/sbin/nologin', NAME)
    account = pwd.getpwnam(NAME)
    group = grp.getgrnam(NAME)
    if account.pw_gid != group.gr_gid or account.pw_uid == 0:
        raise ValueError('The service requires its own unprivileged primary group.')
    RUNTIME.mkdir(mode=0o755)
    command(sys.executable, '-m', 'venv', str(RUNTIME / 'venv'))
    python = RUNTIME / 'venv/bin/python'
    from ax206_dashboard.runtime_requirements import REQUIREMENTS
    command(str(python), '-m', 'pip', 'install', *REQUIREMENTS)
    site = subprocess.check_output([str(python), '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'], text=True).strip()
    shutil.copytree(bundle / 'ax206_dashboard', Path(site) / 'ax206_dashboard')
    protect_runtime(RUNTIME)
    DATA.mkdir(mode=0o750)
    DATA.chmod(0o750)
    os.chown(DATA, 0, group.gr_gid)
    for name in ('config', 'state', 'library', 'logs', 'discovery'):
        directory = DATA / name
        directory.mkdir(mode=0o750)
        directory.chmod(0o750)
        os.chown(directory, 0 if name == 'config' else account.pw_uid, group.gr_gid)
    config = {'version': 1, 'role': role, 'agent_output': agent_output,
              'state_directory': str(DATA / 'state'), 'library_directory': str(DATA / 'library'),
              'log_directory': str(DATA / 'logs'), 'restore_assignments': True,
              'verify_panel_keys': [], 'browser_port': 8765}
    path = DATA / 'config/service.json'
    path.write_text(json.dumps(config, indent=2) + '\n')
    path.chmod(0o640)
    os.chown(path, 0, group.gr_gid)
    for source, target in (('ax206-dashboard.service', UNIT), ('70-ax206-dashboard.rules', RULE),
                           ('ax206-dashboard.conf', TMPFILES)):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((bundle / 'systemd' / source).read_text())
        target.chmod(0o644)
    command('systemd-tmpfiles', '--create', str(TMPFILES))
    command('systemctl', 'daemon-reload')
    command('udevadm', 'control', '--reload-rules')
    # Enable/start is an explicit lifecycle step, including for unpaired agents.
    print('Installed. Pair agent roles first, then systemctl enable --now ax206-dashboard.')


def uninstall():
    command('systemctl', 'disable', '--now', NAME)
    for path in (UNIT, RULE, TMPFILES):
        path.unlink(missing_ok=True)
    command('systemctl', 'daemon-reload')
    command('udevadm', 'control', '--reload-rules')
    # Keep runtime too, so retained credentials can still be revoked or exported.
    print('Removed service registration and USB rule. Runtime, account and private data retained.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'uninstall'))
    parser.add_argument('--role', choices=('engine', 'agent', 'combined'), default='engine')
    parser.add_argument('--agent-output', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'linux' or os.geteuid() != 0:
        parser.error('Run this installer as root on Linux.')
    if args.agent_output and args.role != 'agent':
        parser.error('--agent-output requires the agent role.')
    if args.action == 'install':
        install(Path(__file__).resolve().parent, args.role, args.agent_output)
    else:
        uninstall()
