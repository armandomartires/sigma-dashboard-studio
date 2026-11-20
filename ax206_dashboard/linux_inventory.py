"""Read-only Linux CPU topology and hwmon inventory, without privileged tools."""

from pathlib import Path

from ax206_dashboard.hardware import metric, token


def inventory(root=Path('/sys')):
    root = Path(root)
    rows = {}
    cores = set()
    for cpu in (root / 'devices/system/cpu').glob('cpu[0-9]*'):
        try:
            topology = cpu / 'topology'
            package = int((topology / 'physical_package_id').read_text().strip())
            core = int((topology / 'core_id').read_text().strip())
            if package >= 0 and core >= 0:
                cores.add((package, core))
        except (OSError, ValueError):
            continue
    if cores:
        rows['cpu-cores'] = metric('CPU PHYSICAL CORES', 'cores', len(cores), 'CPU',
                                   '/cpu/cores', 'LINUX SYSFS', 'PROCESSOR', 0)
    for chip in sorted((root / 'class/hwmon').glob('hwmon*')):
        try:
            name = (chip / 'name').read_text().strip()
        except OSError:
            continue
        # hwmonN may change across boots; bind to the canonical parent device.
        parent = (chip / 'device').resolve() if (chip / 'device').exists() else chip.resolve().parent.parent
        for prefix, unit, divisor, group in (('temp', '°C', 1000, 'TEMPERATURES'), ('fan', 'RPM', 1, 'FANS')):
            for sensor in sorted(chip.glob(prefix + '[0-9]*_input')):
                stem = sensor.name.removesuffix('_input')
                try:
                    fault = chip / (stem + '_fault')
                    if fault.exists() and int(fault.read_text().strip()):
                        continue
                    value = int(sensor.read_text().strip()) / divisor
                    if prefix == 'fan' and value < 0:
                        continue
                    label_file = chip / (stem + '_label')
                    label = label_file.read_text().strip() if label_file.exists() else stem
                except (OSError, ValueError):
                    continue
                path = '/linux/hwmon/' + token(str(parent) + '/' + name) + '/' + stem
                rows['linux-' + token(path)] = metric((name + ' ' + label)[:128], unit, value,
                                                      name, path, 'LINUX SYSFS', group, 0 if prefix == 'fan' else 1)
                if prefix == 'temp' and name in ('coretemp', 'k10temp', 'cpu_thermal') and 'cpu-temp' not in rows:
                    rows['cpu-temp'] = {**rows['linux-' + token(path)]}
    return rows
