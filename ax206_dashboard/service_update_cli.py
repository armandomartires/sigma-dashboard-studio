"""Administrator-run offline package upgrade and private snapshot rollback."""

import argparse
from pathlib import Path
import sys

from ax206_dashboard.service_update import Update


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('upgrade', 'rollback', 'recover'))
    parser.add_argument('--package', type=Path)
    parser.add_argument('--wheelhouse', type=Path)
    parser.add_argument('--transaction')
    parser.add_argument('--restore-snapshot', action='store_true',
                        help='Accept replacing current private data with the older snapshot, including revocations.')
    args = parser.parse_args(argv)
    if sys.platform == 'win32':
        from ax206_dashboard.windows_update import WindowsUpdate
        backend = WindowsUpdate()
    elif sys.platform == 'linux':
        from ax206_dashboard.linux_update import LinuxUpdate
        backend = LinuxUpdate()
    else:
        parser.error('Local package transactions currently support Windows and Linux; macOS is on hold.')
    if args.action == 'upgrade':
        if args.package is None or args.transaction is not None or args.restore_snapshot:
            parser.error('upgrade requires --package and creates a new transaction.')
        update = Update(backend)
        # Printed before mutation so interrupted management can be recovered.
        print(f'Transaction: {update.identifier}', flush=True)
        update.upgrade(args.package, wheelhouse=args.wheelhouse)
        print('Upgrade committed; previous runtime and private snapshot retained.')
    else:
        if args.transaction is None or args.package is not None or args.wheelhouse is not None:
            parser.error('rollback/recover requires --transaction; omit package/wheelhouse.')
        if args.action == 'recover' and args.restore_snapshot:
            parser.error('Use rollback --restore-snapshot for a committed update.')
        update = Update(backend, args.transaction)
        update.rollback(restore_snapshot=args.restore_snapshot if args.action == 'rollback' else False)
        print('Previous runtime and private snapshot restored; original running/stopped policy retained.')


if __name__ == '__main__':
    main()
