"""Local readings for the bundled system monitor.

CPU, memory, disk, network, and the clock come from the operating system.
Temperature, GPU, and fan come from LibreHardwareMonitor on Windows when
that process is running, and from lm-sensors files on Linux. The host
agent is a separate program and is not started here.
"""

from __future__ import annotations

import logging
import os
import platform
import socket
import shutil
import time
import threading
import math
import sys
from dataclasses import dataclass

from ax206_dashboard.plugins import Field, system_monitor

log = logging.getLogger("ax206_dashboard.sensors")

_HISTORY = 60


@dataclass(frozen=True)
class Reading:
    value: str
    number: float | None
    decimals: int
    status: str
    hardware: str
    path: str
    provider: str
    history: tuple[float, ...]
    minimum: str
    maximum: str
    sample_times: tuple[float, ...] = ()


@dataclass(frozen=True)
class Sweep:
    readings: dict[str, Reading]
    agent_cpu: str
    provider_line: str
    calls_per_minute: int
    fields: tuple[Field, ...] = ()
    weather: dict | None = None


def displayed_value(reading: Reading, smoothing: str) -> str:
    """The figure on the sensor card. Smoothing averages the recent samples."""

    if reading.number is None or smoothing == "OFF":
        return reading.value
    count = 5 if smoothing == "AVERAGE OF 5" else 3
    points = reading.history[-count:]
    if not points:
        return reading.value
    return _format(sum(points) / len(points), reading.decimals)


def source_value(reading, item):
    from ax206_dashboard.network_display import address_text
    return address_text(displayed_value(reading, item.smoothing), item.field.source,
                        getattr(item, 'include_ipv6', False))


def diagnostic_points(history, now):
    """Return real samples as seconds before the end of the last-minute window."""
    return [(round(now - stamp, 3), number) for stamp, number in history if 0 <= now - stamp <= 60]


def sparkline_maximum(source: str, numbers: dict):
    """Use actual memory capacity for usage graphs; other units auto-scale."""
    total = {'RAM USED GiB': 'RAM TOTAL GiB', 'VRAM USED GiB': 'VRAM TOTAL GiB'}.get(source)
    if total is None and source.endswith('/MEMORY-USED'):
        total = source.removesuffix('/MEMORY-USED') + '/MEMORY-TOTAL'
    maximum = numbers.get(total)
    return maximum if maximum is not None and maximum > 0 else None


def secondary_series_data(widget: dict, values: dict, histories=None) -> dict:
    source = widget.get('secondary_source')
    if not source:
        return {}
    data = {'secondary_value': values.get(source, '—')}
    if histories is not None:
        data['secondary_history'] = list(histories.get(source, ()))
    return data


class SystemSampler:
    def __init__(self, probe=None) -> None:
        self.probe = HostProbe() if probe is None else probe
        self._history: dict[str, list[tuple[float, float]]] = {}
        self._calls: list[float] = []
        self.fields = {field.id: field for field in system_monitor().fields}
        self.intervals = {}
        self._sampled = {}
        self._latest_readings = {}

    def configure(self, fields):
        self.intervals = {item.field.id: item.sample_ms for item in fields}

    def read(self, hardware: bool = False) -> Sweep:
        now = time.monotonic()
        self._calls = [stamp for stamp in self._calls if now - stamp <= 60]
        self._calls.append(now)
        raw: dict = {}
        try:
            raw = self.probe.read(hardware=hardware) or {}
        except Exception as exc:
            log.warning("sensor read failed: %s", exc)
        for ident, item in raw.items():
            meta = item.get('field')
            if meta and ident not in {field.id for field in system_monitor().fields}:
                self.fields[ident] = Field(ident, meta['label'], meta.get('kind', 'READOUT'), meta['unit'], meta['source'],
                    '—' if meta.get('kind') == 'TEXT' else ('0' if item.get('decimals') == 0 else '0.00'),
                    accent=meta.get('accent', '#e8ecef'), refresh=meta.get('refresh', '1000MS'),
                    caution=meta.get('caution', ''), critical=meta.get('critical', ''),
                    group=meta['group'], path=item.get('path', ''))
        readings = {}
        for field in self.fields.values():
            item = raw.get(field.id, {})
            interval = self.intervals.get(field.id, 0) / 1000
            cached = self._latest_readings.get(field.id)
            if cached is not None and interval and now - self._sampled.get(field.id, 0) < interval and (item.get('number') is not None or item.get('text')):
                readings[field.id] = cached
            else:
                readings[field.id] = self._reading(field, item, now)
                self._sampled[field.id] = now
        self._latest_readings = readings
        agent = None
        try:
            agent = self.probe.agent_cpu()
        except Exception as exc:
            log.warning("agent cpu failed: %s", exc)
        return Sweep(readings, _agent_text(agent), _provider_line(readings), len(self._calls), tuple(self.fields.values()))

    def _reading(self, field: Field, item: dict, sampled_at: float) -> Reading:
        decimals = item.get('decimals', _decimals(field.value))
        number = item.get("number")
        if number is not None:
            try:
                number = float(number)
                if not math.isfinite(number):
                    number = None
            except (TypeError, ValueError):
                number = None
        text = item.get("text")
        status = item.get("status")
        if number is None and not text:
            status = status if status and status != 'READING' else "UNAVAILABLE"
            value = "—"
        elif text and number is None:
            status = status or "READING"
            value = str(text)
        else:
            status = status or "READING"
            value = _format(number, 0 if decimals is None else decimals)
        history = self._history.setdefault(field.id, [])
        if number is not None and status == "READING":
            history.append((sampled_at, number))
            del history[:-_HISTORY]
        else:
            history.clear()
        points = tuple(number for _, number in history)
        minimum = _format(min(points), 0 if decimals is None else decimals) if points else "—"
        maximum = _format(max(points), 0 if decimals is None else decimals) if points else "—"
        return Reading(
            value,
            number if status == "READING" else None,
            0 if decimals is None else decimals,
            status,
            str(item.get("hardware") or "—"),
            str(item.get("path") or field.path),
            str(item.get("provider") or "—"),
            points,
            minimum,
            maximum,
            tuple(stamp for stamp, _ in history),
        )


class HostProbe:
    """Counters the process can read without a separate host agent."""

    def __init__(self) -> None:
        from ax206_dashboard.interface_traffic import InterfaceTraffic
        self._interface_traffic = InterfaceTraffic()
        self._cpu_prev: tuple[int, int] | None = None
        self._net_prev: tuple[int, int, float] | None = None
        self._net_rate: tuple[float, float] | None = None
        self._agent_prev: tuple[int, float] | None = None
        self._cpu_name = ""
        self._hardware: dict[str, dict] = {}

    def read(self, hardware: bool = False) -> dict[str, dict]:
        from ax206_dashboard.system_uptime import uptime_row
        if hardware:
            self._hardware = _hardware_sensors()
        cpu_name = self._cpu_name or _cpu_name()
        self._cpu_name = cpu_name
        self._measure_net()
        rows = {
            "cpu-load": self._cpu(cpu_name),
            "cpu-temp": self._from_hardware("cpu-temp", cpu_name, "/cpu/0/temp"),
            "gpu-load": self._from_hardware("gpu-load", "GPU", "/gpu/0/load"),
            "gpu-temp": self._from_hardware("gpu-temp", "GPU", "/gpu/0/temp"),
            "ram": self._ram(),
            "disk": self._disk(),
            "net": self._net("down"),
            "net-up": self._net("up"),
            "fan": self._from_hardware("fan", "FAN", "/fan/0"),
            "clock": self._clock(),
            'uptime': uptime_row(),
            "host": {"text": socket.gethostname(), "hardware": "LOCAL COMPUTER", "path": "/host/name",
                     "provider": "OS", "status": "READING"},
        }
        rows.update(self._hardware)
        rows.update(self._interface_net(rows))
        rows['cpu-threads'] = _number(os.cpu_count() or 1, 0, cpu_name, '/cpu/threads', 'OS COUNTERS')
        memory = _memory_bytes()
        for key, value in zip(('ram-total', 'ram-used'), memory or (None, None)):
            rows[key] = _missing('PHYSICAL MEMORY', '/mem/' + key, 'OS COUNTERS') if value is None else _number(value / 1024**3, 0 if key == 'ram-total' else 2, 'PHYSICAL MEMORY', '/mem/' + key, 'OS COUNTERS')
        if sys.platform == 'darwin':
            from ax206_dashboard.macos_metrics import logical_count
            threads = logical_count()
            rows['cpu-threads'] = (_number(threads, 0, cpu_name, '/cpu/threads', 'MACOS SYSCTL')
                                   if threads is not None else _missing(cpu_name, '/cpu/threads', 'MACOS SYSCTL'))
            for key in ('cpu-load', 'ram', 'ram-total', 'ram-used', 'cpu-threads'):
                rows[key]['provider'] = 'MACOS MACH/SYSCTL'
            # Do not relabel a Windows C: binding as the Mac root volume.
            for key in ('disk', 'net', 'net-up'):
                rows[key] = _missing(rows[key]['hardware'], rows[key]['path'], 'UNAVAILABLE ON MACOS')
        return rows

    def _interface_net(self, rows):
        from ax206_dashboard.hardware import metric
        interfaces = [(key, item) for key, item in rows.items()
                      if key.startswith('interface-') and key.endswith('-ip')]
        if not interfaces:
            self._interface_traffic.previous.clear()
            return {}
        rates = self._interface_traffic.sample()
        found = {}
        for ident, item in interfaces:
            tag = ident.removeprefix('interface-').removesuffix('-ip')
            name = item['field']['label'].removesuffix(' IP')
            pair = rates.get(tag, (None, None))
            for direction, number in zip(('in', 'out'), pair):
                reading = metric(f'{name} {direction.upper()}', 'MB/S', number, item['hardware'],
                                 item['path'].removesuffix('/ip') + '/' + direction,
                                 'WINDOWS INTERFACE COUNTERS', 'NETWORK INTERFACES', 3)
                reading['field'].update(kind='SPARKLINE', accent='#7fe7ff')
                found[f'interface-{tag}-{direction}'] = reading
        return found

    def agent_cpu(self) -> float | None:
        used = _process_used()
        now = time.monotonic()
        if used is None:
            return None
        previous = self._agent_prev
        self._agent_prev = (used, now)
        if previous is None:
            return None
        elapsed = now - previous[1]
        if elapsed <= 0:
            return None
        # Process time is 100ns units on Windows and microseconds from rusage.
        delta = used - previous[0]
        if os.name == "nt":
            percent = (delta / 1e7) / elapsed * 100
        else:
            percent = (delta / 1e6) / elapsed * 100
        cores = os.cpu_count() or 1
        return max(0.0, min(100.0, percent / cores))

    def _cpu(self, cpu_name: str) -> dict:
        sample = _cpu_counter()
        if sample is None:
            return _missing(cpu_name, "/cpu/0/load", "WINDOWS COUNTERS")
        previous = self._cpu_prev
        self._cpu_prev = sample
        if previous is None or sample[1] == previous[1]:
            time.sleep(0.05)
            second = _cpu_counter()
            if second is None or second[1] == sample[1]:
                return _missing(cpu_name, "/cpu/0/load", "WINDOWS COUNTERS")
            previous, sample = sample, second
            self._cpu_prev = sample
        total = sample[1] - previous[1]
        idle = sample[0] - previous[0]
        if total <= 0:
            return _missing(cpu_name, "/cpu/0/load", "WINDOWS COUNTERS")
        return _number((1 - idle / total) * 100, 0, cpu_name, "/cpu/0/load", "WINDOWS COUNTERS")

    def _ram(self) -> dict:
        percent = _memory_percent()
        if percent is None:
            return _missing("PHYSICAL MEMORY", "/mem/0/used", "WINDOWS COUNTERS")
        return _number(percent, 0, "PHYSICAL MEMORY", "/mem/0/used", "WINDOWS COUNTERS")

    def _disk(self) -> dict:
        root = os.environ.get("SYSTEMDRIVE", "C:") + "\\" if os.name == "nt" else "/"
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            return _missing("DISK C:", "/disk/c/used", "WINDOWS COUNTERS")
        if usage.total <= 0:
            return _missing("DISK C:", "/disk/c/used", "WINDOWS COUNTERS")
        return _number(usage.used / usage.total * 100, 0, "DISK C:", "/disk/c/used", "WINDOWS COUNTERS")

    def _measure_net(self) -> None:
        self._net_rate = None
        totals = _net_octets()
        now = time.monotonic()
        if totals is None:
            return
        previous = self._net_prev
        if previous is None:
            time.sleep(0.05)
            second = _net_octets()
            later = time.monotonic()
            if second is None:
                return
            previous = (totals[0], totals[1], now)
            totals = second
            now = later
        self._net_prev = (totals[0], totals[1], now)
        elapsed = now - previous[2]
        if elapsed <= 0:
            return
        self._net_rate = (
            max(0, totals[0] - previous[0]) / elapsed / 1_000_000,
            max(0, totals[1] - previous[1]) / elapsed / 1_000_000,
        )

    def _net(self, direction: str) -> dict:
        path = "/net/0/down" if direction == "down" else "/net/0/up"
        if self._net_rate is None:
            return _missing("NETWORK", path, "WINDOWS COUNTERS")
        value = self._net_rate[0] if direction == "down" else self._net_rate[1]
        return _number(value, 1, "NETWORK", path, "WINDOWS COUNTERS")

    def _clock(self) -> dict:
        return {
            "text": time.strftime("%H:%M:%S"),
            "number": None,
            "hardware": platform.node() or "HOST",
            "path": "/host/clock",
            "provider": "HOST CLOCK",
            "status": "READING",
        }

    def _from_hardware(self, field_id: str, hardware: str, path: str) -> dict:
        found = self._hardware.get(field_id)
        if not found:
            provider = "LIBREHARDWAREMONITOR" if os.name == "nt" else "LM-SENSORS"
            return _missing(hardware, path, provider)
        provider = str(found.get("provider") or "LIBREHARDWAREMONITOR")
        name = str(found.get("hardware") or hardware)
        return _number(float(found["number"]), int(found.get("decimals", 0)), name, path, provider)


def _number(number: float, decimals: int, hardware: str, path: str, provider: str) -> dict:
    return {
        "number": number,
        "decimals": decimals,
        "hardware": hardware,
        "path": path,
        "provider": provider,
        "status": "READING",
    }


def _missing(hardware: str, path: str, provider: str) -> dict:
    return {"number": None, "hardware": hardware, "path": path, "provider": provider, "status": "UNAVAILABLE"}


def _format(number: float, decimals: int) -> str:
    if decimals <= 0:
        return str(int(round(number)))
    return f"{number:.{decimals}f}"


def _decimals(example: str) -> int | None:
    try:
        float(example)
    except ValueError:
        return None
    if "." in example:
        return len(example.split(".", 1)[1])
    return 0


def _agent_text(percent: float | None) -> str:
    if percent is None:
        return "—"
    return str(int(round(percent)))


def _provider_line(readings: dict[str, Reading]) -> str:
    live = {reading.provider for reading in readings.values() if reading.status == "READING"}
    if sys.platform == 'darwin':
        return 'macOS native CPU, memory, uptime and root-volume counters. GPU, temperature and fan sensors are unavailable.'
    if "LIBREHARDWAREMONITOR" in live:
        return "LibreHardwareMonitor is reading hardware sensors. The host agent is not running."
    if "LM-SENSORS" in live:
        return "lm-sensors is reading hardware sensors. The host agent is not running."
    return (
        "Windows counters are reading CPU, memory, disk, and network. "
        "Temperature, GPU, and fan need LibreHardwareMonitor when it is running. "
        "The host agent is not running."
    )


def _cpu_name() -> str:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                name, _kind = winreg.QueryValueEx(key, "ProcessorNameString")
            return " ".join(str(name).split())
        except OSError:
            return "CPU"
    return platform.processor() or "CPU"


def _cpu_counter() -> tuple[int, int] | None:
    if sys.platform == 'darwin':
        from ax206_dashboard.macos_metrics import cpu_counter
        return cpu_counter()
    if os.name == "nt":
        return _windows_cpu()
    return _posix_cpu()


def _windows_cpu() -> tuple[int, int] | None:
    import ctypes

    class FileTime(ctypes.Structure):
        _fields_ = [("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32)]

    idle, kernel, user = FileTime(), FileTime(), FileTime()
    ok = ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    if not ok:
        return None
    idle_ticks = (idle.hi << 32) | idle.lo
    total = ((kernel.hi << 32) | kernel.lo) + ((user.hi << 32) | user.lo)
    return idle_ticks, total


def _posix_cpu() -> tuple[int, int] | None:
    stat = "/proc/stat"
    try:
        line = open(stat, encoding="utf-8").readline()
    except OSError:
        return None
    parts = line.split()
    if not parts or parts[0] != "cpu":
        return None
    try:
        numbers = [int(part) for part in parts[1:]]
    except ValueError:
        return None
    if len(numbers) < 4:
        return None
    return numbers[3], sum(numbers)


def _memory_percent() -> float | None:
    if sys.platform == 'darwin':
        from ax206_dashboard.macos_metrics import memory_bytes
        memory = memory_bytes()
        return memory[1] / memory[0] * 100 if memory else None
    if os.name == "nt":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return float(status.dwMemoryLoad)
    try:
        text = open("/proc/meminfo", encoding="utf-8").read()
    except OSError:
        return None
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        number = rest.strip().split(" ")[0]
        if number.isdigit():
            values[key] = int(number)
    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    if not total or available is None:
        return None
    return (total - available) / total * 100


def _net_octets() -> tuple[int, int] | None:
    if sys.platform == 'darwin':
        return None
    if os.name == "nt":
        return _windows_net()
    return _posix_net()


def _windows_net() -> tuple[int, int] | None:
    import ctypes

    class IfRow(ctypes.Structure):
        _fields_ = [
            ("wszName", ctypes.c_wchar * 256),
            ("dwIndex", ctypes.c_ulong),
            ("dwType", ctypes.c_ulong),
            ("dwMtu", ctypes.c_ulong),
            ("dwSpeed", ctypes.c_ulong),
            ("dwPhysAddrLen", ctypes.c_ulong),
            ("bPhysAddr", ctypes.c_ubyte * 8),
            ("dwAdminStatus", ctypes.c_ulong),
            ("dwOperStatus", ctypes.c_ulong),
            ("dwLastChange", ctypes.c_ulong),
            ("dwInOctets", ctypes.c_ulong),
            ("dwInUcastPkts", ctypes.c_ulong),
            ("dwInNUcastPkts", ctypes.c_ulong),
            ("dwInDiscards", ctypes.c_ulong),
            ("dwInErrors", ctypes.c_ulong),
            ("dwInUnknownProtos", ctypes.c_ulong),
            ("dwOutOctets", ctypes.c_ulong),
            ("dwOutUcastPkts", ctypes.c_ulong),
            ("dwOutNUcastPkts", ctypes.c_ulong),
            ("dwOutDiscards", ctypes.c_ulong),
            ("dwOutErrors", ctypes.c_ulong),
            ("dwOutQLen", ctypes.c_ulong),
            ("dwDescrLen", ctypes.c_ulong),
            ("bDescr", ctypes.c_char * 256),
        ]

    table = ctypes.windll.iphlpapi.GetIfTable
    table.restype = ctypes.c_ulong
    size = ctypes.c_ulong(65536)
    buffer = ctypes.create_string_buffer(size.value)
    code = table(buffer, ctypes.byref(size), False)
    if code == 122:
        buffer = ctypes.create_string_buffer(size.value)
        code = table(buffer, ctypes.byref(size), False)
    if code != 0:
        return None
    count = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ulong)).contents.value
    if count <= 0:
        return None
    base = ctypes.addressof(buffer) + ctypes.sizeof(ctypes.c_ulong)
    # The row array is aligned to the row's own alignment.
    align = ctypes.alignment(IfRow)
    if base % align:
        base += align - (base % align)
    incoming = 0
    outgoing = 0
    seen = False
    for index in range(count):
        row = IfRow.from_address(base + index * ctypes.sizeof(IfRow))
        if row.dwType == 24 or row.dwOperStatus not in (4, 5):
            continue
        incoming += int(row.dwInOctets)
        outgoing += int(row.dwOutOctets)
        seen = True
    if not seen:
        return None
    return incoming, outgoing


def _posix_net() -> tuple[int, int] | None:
    try:
        lines = open("/proc/net/dev", encoding="utf-8").read().splitlines()[2:]
    except OSError:
        return None
    incoming = 0
    outgoing = 0
    seen = False
    for line in lines:
        name, _, rest = line.partition(":")
        if name.strip() == "lo":
            continue
        parts = rest.split()
        if len(parts) < 9:
            continue
        try:
            incoming += int(parts[0])
            outgoing += int(parts[8])
        except ValueError:
            continue
        seen = True
    if not seen:
        return None
    return incoming, outgoing


def _process_used() -> int | None:
    if os.name == "nt":
        import ctypes

        class FileTime(ctypes.Structure):
            _fields_ = [("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32)]

        created, exited, kernel, user = FileTime(), FileTime(), FileTime(), FileTime()
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if not ctypes.windll.kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return None
        kernel_ticks = (kernel.hi << 32) | kernel.lo
        user_ticks = (user.hi << 32) | user.lo
        return kernel_ticks + user_ticks
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF)
    except (ImportError, OSError, AttributeError):
        return None
    return int((usage.ru_utime + usage.ru_stime) * 1_000_000)


def _hardware_sensors(reader=None) -> dict[str, dict]:
    found: dict[str, dict] = {}
    if sys.platform == 'darwin':
        from ax206_dashboard.macos_metrics import inventory
        return inventory()
    if os.name == "nt":
        from ax206_dashboard.hardware import poll_hardware
        found.update(poll_hardware(reader))
        if 'cpu-temp' not in found:
            found.update({key: value for key, value in _external_hardware().items() if key not in found})
        return found
    from ax206_dashboard.linux_inventory import inventory
    found.update(inventory())
    if 'cpu-temp' in found:
        return found
    zone = "/sys/class/thermal/thermal_zone0/temp"
    try:
        milli = int(open(zone, encoding="utf-8").read().strip())
    except (OSError, ValueError):
        return found
    found["cpu-temp"] = {"number": milli / 1000, "decimals": 1, "hardware": "CPU", "provider": "LM-SENSORS"}
    return found


_external_result = {}
_external_thread = None
_external_at = 0


def _external_hardware():
    global _external_thread, _external_at
    def poll():
        global _external_result
        _external_result = _libre_hardware()
    if time.monotonic() - _external_at >= 10 and (_external_thread is None or not _external_thread.is_alive()):
        _external_at = time.monotonic()
        _external_thread = threading.Thread(target=poll, daemon=True)
        _external_thread.start()
    return _external_result


def _libre_hardware() -> dict[str, dict]:
    import json
    import subprocess

    if not _running("LibreHardwareMonitor.exe"):
        return {}
    script = (
        "Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction Stop "
        "| Select-Object Name,SensorType,Value,Identifier,Parent | ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=0x08000000,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if completed.returncode != 0 or not completed.stdout.strip():
        return {}
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {}
    rows = payload if isinstance(payload, list) else [payload]
    from ax206_dashboard.hardware import libre_rows
    for row in rows:
        parent = str(row.get('Parent', ''))
        row['Hardware'] = parent or 'HARDWARE'
        row['HardwareType'] = 'Cpu' if 'cpu' in parent.lower() else ('Gpu' if 'gpu' in parent.lower() else 'Motherboard')
    return libre_rows(rows)



def _running(image: str) -> bool:
    import subprocess

    if os.name != "nt":
        return False
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=0x08000000,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return image.lower() in completed.stdout.lower()


def _pick(rows: list, sensor_type: str, hints: tuple[str, ...]) -> tuple[str, float] | None:
    ranked: list[tuple[int, str, float]] = []
    for item in rows:
        if not isinstance(item, dict) or item.get("SensorType") != sensor_type:
            continue
        name = str(item.get("Name", ""))
        lowered = name.lower()
        rank = None
        for index, hint in enumerate(hints):
            if hint and hint not in lowered:
                continue
            if hint == "" or hint in lowered:
                rank = index
                break
        if rank is None:
            continue
        try:
            value = float(item["Value"])
        except (TypeError, ValueError, KeyError):
            continue
        ranked.append((rank, name, value))
    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0])
    _rank, name, value = ranked[0]
    return name, value


class LiveSystemSampler(SystemSampler):
    """Keep slow external hardware queries out of the frame deadline."""

    def __init__(self, *, hardware_poll=None) -> None:
        super().__init__()
        self._hardware_poll = hardware_poll
        self._hardware_thread = None

    def read(self, hardware: bool = False) -> Sweep:
        if hardware and (self._hardware_thread is None or not self._hardware_thread.is_alive()):
            self._hardware_thread = threading.Thread(target=self._poll_hardware, daemon=True)
            self._hardware_thread.start()
        return super().read(hardware=False)

    def _poll_hardware(self) -> None:
        try:
            # Replace the cache atomically; the frame worker reads the previous
            # complete hardware sample while external tools are running.
            self.probe._hardware = (self._hardware_poll or _hardware_sensors)()
        except Exception:
            log.exception("background hardware sample failed")


class SensorFeed:
    """One sampled timeline shared by every panel and the source inspector."""

    def __init__(self, hardware=True, weather=None, *, sampler=None, initial_fields=None):
        from ax206_dashboard.weather import WeatherFeed
        self.weather = weather if weather is not None else WeatherFeed()
        self.sampler = LiveSystemSampler() if sampler is None else sampler
        self.local_agent_id = getattr(self.sampler, 'agent_id', None)
        self._sampler_lock = threading.Lock()
        self._fields = ()
        self.hardware = hardware
        if initial_fields is None:
            self.latest = self.sampler.read()
        else:
            self.configure(initial_fields)
            # The service can restore assignments while Windows telemetry is still starting.
            self.latest = Sweep({}, '—', 'Waiting for the first local sample.', 0)
        self.sequence = 0
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def _run(self):
        while not self.stopped.is_set():
            started = time.monotonic()
            with self._sampler_lock:
                self.latest = self.sampler.read(hardware=self.hardware)
            self.sequence += 1
            self.stopped.wait(max(0, 1 - (time.monotonic() - started)))

    def read(self, hardware=False):
        from dataclasses import replace
        from ax206_dashboard.weather import weather_reading

        sweep, state = self.latest, self.weather.snapshot()
        return replace(sweep, readings=dict(sweep.readings, outdoor=weather_reading(state)), weather=state)

    def configure(self, fields):
        with self._sampler_lock:
            self._fields = tuple(fields)
            self.sampler.configure(self._fields)

    def replace_sampler(self, sampler):
        with self._sampler_lock:
            sampler.configure(self._fields)
            self.sampler = sampler

    def close(self):
        self.stopped.set()
        self.worker.join(timeout=1)
        self.weather.close()


def _memory_bytes() -> tuple[int, int] | None:
    """Physical total and used bytes; available includes reclaimable memory."""
    if sys.platform == 'darwin':
        from ax206_dashboard.macos_metrics import memory_bytes
        return memory_bytes()
    if os.name == 'nt':
        import ctypes
        class Status(ctypes.Structure):
            _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [
                (key, ctypes.c_ulonglong) for key in ('total', 'available', 'page', 'page_available', 'virtual', 'virtual_available', 'extended')]
        status = Status()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.total), int(status.total - status.available)
        return None
    try:
        from pathlib import Path
        values = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, _, rest = line.partition(':')
            values[key] = int(rest.strip().split()[0]) * 1024
        return values['MemTotal'], values['MemTotal'] - values['MemAvailable']
    except (OSError, KeyError, ValueError):
        return None
