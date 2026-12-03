"""Optional hardware providers and stable, discovered sensor identities.

Slow providers run on the sampler's hardware thread, never on Tk or the
USB frame deadline. Values not exposed by a driver remain unavailable.
"""

from __future__ import annotations

import csv
import ctypes
import hashlib
import json
import logging
import math
import ipaddress
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

GIB = 1024 ** 3
log = logging.getLogger('ax206_dashboard.hardware')


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def token(identity):
    return hashlib.sha256(str(identity).encode()).hexdigest()[:12]


def metric(label, unit, value, hardware, path, provider, group, decimals=1):
    return {'number': number(value), 'decimals': decimals, 'hardware': hardware,
            'path': path, 'provider': provider,
            'field': {'label': label, 'unit': unit, 'source': path.upper(), 'group': group}}


def command(args, timeout=3):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode != 0:
            log.warning('hardware query failed: %s (exit %s)', Path(args[0]).name, result.returncode)
            return ''
        return result.stdout
    except (OSError, subprocess.TimeoutExpired):
        log.warning('hardware query unavailable or timed out: %s', Path(args[0]).name)
        return ''


class MonitorReader:
    """One persistent bundled LHM reader; stdin EOF also ends the child."""

    def __init__(self):
        self.process = None
        self.latest = []
        self.sampled = 0
        self.retry = 0
        self.lock = threading.Lock()
        self.closed = False
        self.external = None
        self.external_sampled = 0
        self.service_feed = None

    def inject(self, rows):
        with self.lock:
            self.external = list(rows)
            self.external_sampled = time.monotonic()

    def read(self):
        with self.lock:
            if self.closed:
                return []
            if self.service_feed is not None:
                rows = self.service_feed()
                if rows is not None:
                    return rows
            now = time.monotonic()
            if self.external is not None and now - self.external_sampled < 5:
                return list(self.external)
            if (self.process is None or self.process.poll() is not None) and now >= self.retry:
                self.retry = now + 15
                path = Path(__file__).parent / 'third_party/librehardwaremonitor/Ax206.Monitor.exe'
                if os.name == 'nt' and path.is_file():
                    try:
                        self.process = subprocess.Popen([str(path), '--stream'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                        threading.Thread(target=self._receive, args=(self.process,), daemon=True).start()
                    except OSError:
                        pass
            return list(self.latest) if now - self.sampled < 5 else []

    def _receive(self, process):
        try:
            for line in process.stdout:
                payload = json.loads(line)
                with self.lock:
                    self.latest = payload.get('sensors', [])
                    self.sampled = time.monotonic()
        except (OSError, ValueError):
            if process.poll() is None:
                process.terminate()
        finally:
            process.stdout.close()

    def close(self):
        with self.lock:
            self.closed = True
            process = self.process
            self.process = None
        if process is not None:
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1)


monitor = MonitorReader()


def libre_rows(rows):
    found = {}
    gpus = {}
    cpu_candidates = []
    fans = []
    for row in rows:
        name = str(row.get('Name', ''))
        device = str(row.get('Hardware', row.get('Parent', 'HARDWARE')))
        path = str(row.get('Identifier', ''))
        kind = row.get('SensorType')
        hardware_type = str(row.get('HardwareType', '')).lower()
        value = number(row.get('Value'))
        if kind == 'Fan' and path:
            key = 'fan-' + token(path)
            found[key] = metric(f'FAN {token(path)[:6]} {name}', 'RPM', value, device, path,
                                'LIBREHARDWAREMONITOR', 'COOLING', 0)
            fans.append(found[key])
        if kind == 'Temperature' and hardware_type == 'cpu':
            if any(hint in name.lower() for hint in ('package', 'tctl', 'tdie')) and value is not None and value > 0:
                cpu_candidates.append((name, device, path, value))
        if hardware_type.startswith('gpu'):
            identity = str(row.get('Parent', device))
            gpus.setdefault(identity, []).append(row)
    if cpu_candidates:
        name, device, path, value = cpu_candidates[0]
        found['cpu-temp'] = metric('CPU TEMP', '°C', value, device, path, 'LIBREHARDWAREMONITOR', 'PROCESSOR')
    if fans:
        found['fan'] = fans[0]
    for index, (identity, sensors) in enumerate(sorted(gpus.items())):
        tag = token(identity)
        for suffix, sensor_type, names, unit, divisor in (
            ('load', 'Load', ('gpu core', 'gpu total'), '%', 1),
            ('temp', 'Temperature', ('gpu core',), '°C', 1),
            ('memory-total', 'SmallData', ('gpu memory total',), 'GiB', 1024),
            ('memory-used', 'SmallData', ('gpu memory used',), 'GiB', 1024),
        ):
            candidates = [row for row in sensors if row.get('SensorType') == sensor_type
                          and str(row.get('Name', '')).lower() in names]
            if not candidates:
                continue
            row = candidates[0]
            value = number(row.get('Value'))
            value = value / divisor if value is not None else None
            item = metric(f'GPU {tag[:6]} {suffix.upper()}', unit, value, str(row.get('Hardware', identity)),
                          f'{identity}/{suffix}', 'LIBREHARDWAREMONITOR', 'GRAPHICS',
                          0 if suffix == 'memory-total' else (2 if divisor != 1 else 1))
            found[f'gpu-{tag}-{suffix}'] = item
            if index == 0:
                found[{'load': 'gpu-load', 'temp': 'gpu-temp', 'memory-total': 'vram-total', 'memory-used': 'vram-used'}[suffix]] = item
    return found


def cuda_cores(uuid):
    """NVML reports CUDA cores where the installed driver supports the call."""
    if os.name != 'nt':
        return None
    try:
        nvml = ctypes.CDLL('nvml.dll')
        if nvml.nvmlInit_v2() != 0:
            return None
        try:
            handle = ctypes.c_void_p()
            count = ctypes.c_uint()
            if nvml.nvmlDeviceGetHandleByUUID(uuid.encode(), ctypes.byref(handle)) != 0:
                return None
            if nvml.nvmlDeviceGetNumGpuCores(handle, ctypes.byref(count)) == 0:
                return count.value
        finally:
            nvml.nvmlShutdown()
    except (OSError, AttributeError):
        return None


def nvidia_rows(text, cores=cuda_cores):
    found = {}
    rows = sorted(csv.reader(text.splitlines(), skipinitialspace=True), key=lambda row: row[1] if len(row) > 1 else '')
    for index, row in enumerate(rows):
        if len(row) != 6:
            continue
        name, uuid, load, temp, total, used = (part.strip() for part in row)
        tag = token(uuid)
        for suffix, label, unit, value, decimals, alias in (
            ('load', 'LOAD', '%', number(load), 0, 'gpu-load'),
            ('temp', 'TEMP', '°C', number(temp), 1, 'gpu-temp'),
            ('cores', 'CUDA CORES', 'cores', cores(uuid), 0, 'gpu-cores'),
            ('memory-total', 'VRAM TOTAL', 'GiB', None if number(total) is None else float(total) / 1024, 0, 'vram-total'),
            ('memory-used', 'VRAM USED', 'GiB', None if number(used) is None else float(used) / 1024, 2, 'vram-used'),
        ):
            item = metric(f'GPU {tag[:6]} {label}', unit, value, name, f'/gpu/{uuid}/{suffix}', 'NVIDIA-SMI / NVML', 'GRAPHICS', decimals)
            found[f'gpu-{tag}-{suffix}'] = item
            if index == 0:
                found[alias] = item
    return found


_INVENTORY = r'''
$ErrorActionPreference='Continue'
@{
Cpu=@(Get-CimInstance Win32_Processor | Select-Object NumberOfCores)
Disks=@(Get-CimInstance Win32_DiskDrive | Select-Object Index,Model,Size,SerialNumber,PNPDeviceID)
Links=@(Get-CimInstance Win32_DiskDriveToDiskPartition | ForEach-Object { @{Disk=$_.Antecedent.DeviceID;Partition=$_.Dependent.DeviceID} })
Mounts=@(Get-CimInstance Win32_LogicalDiskToPartition | ForEach-Object { @{Partition=$_.Antecedent.DeviceID;Volume=$_.Dependent.DeviceID} })
Volumes=@(Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID,VolumeName,DriveType,Size,FreeSpace)
MountedVolumes=@(Get-CimInstance Win32_Volume | Select-Object DeviceID,Label,Capacity,FreeSpace)
VolumeMounts=@(Get-CimInstance Win32_MountPoint | ForEach-Object { @{Path=$_.Directory.Name;Volume=$_.Volume.DeviceID} })
Perf=@(Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk -ErrorAction SilentlyContinue | Select-Object Name,DiskReadBytesPersec,DiskWriteBytesPersec)
} | ConvertTo-Json -Depth 5 -Compress
'''

_NETWORK_INTERFACES = r'''
$ErrorActionPreference='Stop'
$visible=@{}
Get-NetAdapter | ForEach-Object { $visible[$_.InterfaceGuid.ToString().Trim('{}').ToLowerInvariant()]=$true }
$interfaces=@([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
    $visible.ContainsKey($_.Id.Trim('{}').ToLowerInvariant()) -or $_.NetworkInterfaceType -eq 'Loopback'
} | ForEach-Object {
    @{Id=$_.Id;Name=$_.Name;Description=$_.Description;Status=$_.OperationalStatus.ToString();
      Addresses=@($_.GetIPProperties().UnicastAddresses | ForEach-Object { $_.Address.ToString() })}
})
ConvertTo-Json -InputObject $interfaces -Depth 4 -Compress
'''


def network_interface_rows(interfaces):
    if not isinstance(interfaces, list):
        raise ValueError('Invalid network interface inventory.')
    found, summary = {}, []
    for row in sorted(interfaces, key=lambda item: str(item.get('Name', '')).casefold()):
        identity = str(row.get('Id') or '').strip('{}').casefold()
        if not identity:
            continue
        name = str(row.get('Name') or row.get('Description') or identity)
        state = str(row.get('Status') or 'Unknown').upper()
        addresses = set()
        for value in row.get('Addresses') or []:
            try:
                addresses.add(str(ipaddress.ip_address(str(value))))
            except ValueError:
                continue
        addresses = sorted(addresses, key=lambda value: (ipaddress.ip_address(value).version, value))
        text = '\n'.join(addresses) if addresses else 'NO IP ADDRESS'
        if state != 'UP':
            text += f'\n[{state}]'
        tag = token(identity)
        item = metric(f'{name} IP', '', None, f'{name} · {state} · {row.get("Description") or name}',
                      f'/net/interface/{tag}/ip', 'WINDOWS NETWORK', 'NETWORK INTERFACES')
        item.update(text=text, status='READING' if addresses else 'UNAVAILABLE')
        item['field'].update(kind='TEXT')
        found[f'interface-{tag}-ip'] = item
        summary.append(f'{name} [{state}]: ' + (', '.join(addresses) if addresses else 'NO IP ADDRESS'))
    found['network-interfaces'] = {
        'text': '\n'.join(summary) if summary else 'NO NETWORK INTERFACES',
        'hardware': 'NETWORK INTERFACES', 'path': '/net/interfaces',
        'provider': 'WINDOWS NETWORK', 'status': 'READING',
    }
    return found


def inventory_rows(payload):
    found = mounted_volume_rows(payload)
    core_counts = [number(cpu.get('NumberOfCores')) for cpu in payload.get('Cpu', [])]
    if core_counts and all(value is not None for value in core_counts):
        found['cpu-cores'] = metric('CPU PHYSICAL CORES', 'cores', sum(core_counts), 'CPU', '/cpu/cores', 'WINDOWS CIM', 'PROCESSOR', 0)
    partitions = {}
    for link in payload.get('Links', []):
        disk = re.search(r'PHYSICALDRIVE(\d+)', str(link.get('Disk', link.get('Antecedent', ''))), re.I)
        part = re.search(r'Disk #\d+, Partition #\d+', str(link.get('Partition', link.get('Dependent', ''))))
        if disk and part:
            partitions[part[0]] = int(disk[1])
    owners = {}
    for mount in payload.get('Mounts', []):
        part = re.search(r'Disk #\d+, Partition #\d+', str(mount.get('Partition', mount.get('Antecedent', ''))))
        volume = re.search(r'([A-Za-z]:)', str(mount.get('Volume', mount.get('Dependent', ''))))
        if part and volume and part[0] in partitions:
            owners.setdefault(volume[1], set()).add(partitions[part[0]])
    for disk in payload.get('Disks', []):
        index = int(disk['Index'])
        serial = str(disk.get('SerialNumber') or '').strip()
        pnp = str(disk.get('PNPDeviceID') or '').strip()
        tag = token(serial or pnp or f"{disk.get('Model')}:{index}")
        device = str(disk.get('Model', f'DISK {index}'))
        volumes = [v for v in payload.get('Volumes', []) if owners.get(v.get('DeviceID')) == {index}]
        used = sum(float(v['Size']) - float(v['FreeSpace']) for v in volumes if v.get('Size') is not None and v.get('FreeSpace') is not None) if volumes else None
        if any(index in disks and len(disks) > 1 for disks in owners.values()):
            used = None
        perf = next((row for row in payload.get('Perf', []) if str(row.get('Name', '')).split(' ')[0] == str(index)), {})
        for suffix, label, unit, value in (
            ('total', 'TOTAL', 'GiB', None if number(disk.get('Size')) is None else float(disk['Size']) / GIB),
            ('used', 'VOLUME DATA USED', 'GiB', None if used is None else used / GIB),
            ('read', 'READ', 'MB/S', None if number(perf.get('DiskReadBytesPersec')) is None else float(perf['DiskReadBytesPersec']) / 1_000_000),
            ('write', 'WRITE', 'MB/S', None if number(perf.get('DiskWriteBytesPersec')) is None else float(perf['DiskWriteBytesPersec']) / 1_000_000),
        ):
            found[f'drive-{tag}-{suffix}'] = metric(f'DISK {index} {label}', unit, value, device,
                f'/drive/{tag}/{suffix}', 'WINDOWS CIM', f'PHYSICAL DRIVES · DISK {index} · {device}', 2)
    return found


def mounted_volume_rows(payload):
    """Mounted filesystem usage, independent of physical disk attribution."""
    mounts = {}
    for volume in payload.get('Volumes', []):
        letter = str(volume.get('DeviceID') or '').upper()
        if re.fullmatch(r'[A-Z]:', letter):
            mounts[letter] = (volume.get('VolumeName'), volume.get('Size'), volume.get('FreeSpace'))
    volumes = {str(volume.get('DeviceID') or '').casefold(): volume
               for volume in payload.get('MountedVolumes', [])}
    for mount in payload.get('VolumeMounts', []):
        path = str(mount.get('Path') or '').rstrip('\\')
        if not re.match(r'^[A-Za-z]:\\', path):
            continue  # Letter roots are already supplied by Win32_LogicalDisk.
        volume = volumes.get(str(mount.get('Volume') or '').casefold())
        if volume is not None:
            mounts.setdefault(path, (volume.get('Label'), volume.get('Capacity'), volume.get('FreeSpace')))
    found = {}
    for path, (label, size, free) in sorted(mounts.items(), key=lambda item: item[0].casefold()):
        if path == 'C:':
            continue  # Preserve the existing fast disk/C: source and its settings.
        letter = re.fullmatch(r'([A-Z]):', path)
        ident = letter[1].lower() if letter else token(path.casefold())
        total, available = number(size), number(free)
        usage = None
        if total is not None and total > 0 and available is not None and 0 <= available <= total:
            usage = (total - available) / total * 100
        name = f'DISK {path}'
        device = f'{path} · {label}' if label else path
        item = metric(name, '%', usage, device, f'/disk/{ident}/used', 'WINDOWS CIM',
                      f'MOUNTED DRIVES · {device}', 0)
        item['field'].update(kind='METER', source=name.upper(), accent='#ffc857', refresh='5000MS', caution='80', critical='95')
        found[f'disk-{ident}'] = item
    return found


_inventory_cache = {}
_inventory_at = 0
_inventory_lock = threading.Lock()
_inventory_thread = None
_network_cache = {}
_network_at = 0
_network_lock = threading.Lock()
_network_thread = None


def _refresh_network():
    global _network_cache
    text = command(['powershell', '-NoProfile', '-NonInteractive', '-Command', _NETWORK_INTERFACES], timeout=15)
    try:
        rows = network_interface_rows(json.loads(text))
    except (ValueError, TypeError, KeyError, AttributeError):
        rows = {}
    with _network_lock:
        _network_cache = rows


def _refresh_inventory():
    global _inventory_cache
    text = command(['powershell', '-NoProfile', '-NonInteractive', '-Command', _INVENTORY], timeout=10)
    try:
        rows = inventory_rows(json.loads(text))
    except (ValueError, TypeError, KeyError):
        rows = {}
    with _inventory_lock:
        _inventory_cache = rows


def poll_hardware(reader=None):
    global _inventory_at, _inventory_thread, _network_at, _network_thread
    found = libre_rows((monitor if reader is None else reader).read())
    executable = shutil.which('nvidia-smi')
    if executable:
        text = command([executable, '--query-gpu=name,uuid,utilization.gpu,temperature.gpu,memory.total,memory.used', '--format=csv,noheader,nounits'])
        nvidia = nvidia_rows(text)
        # Prefer UUID identities over duplicate LHM adapter-index identities.
        if nvidia:
            found = {key: row for key, row in found.items() if not (key.startswith('gpu-') and 'nvidia' in str(row.get('path', '')).lower())}
            found.update(nvidia)
    if os.name == 'nt':
        with _inventory_lock:
            if time.monotonic() - _inventory_at >= 10 and (_inventory_thread is None or not _inventory_thread.is_alive()):
                _inventory_at = time.monotonic()
                _inventory_thread = threading.Thread(target=_refresh_inventory, daemon=True)
                _inventory_thread.start()
            found.update(_inventory_cache)
        with _network_lock:
            if time.monotonic() - _network_at >= 10 and (_network_thread is None or not _network_thread.is_alive()):
                _network_at = time.monotonic()
                _network_thread = threading.Thread(target=_refresh_network, daemon=True)
                _network_thread.start()
            found.update(_network_cache)
    return found
