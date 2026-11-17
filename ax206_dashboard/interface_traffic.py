"""Fast Windows interface counters and independent per-adapter rate baselines."""

import ctypes as ct
import hashlib
import os
import time
import uuid


class _Guid(ct.Structure):
    _fields_ = [('a', ct.c_uint32), ('b', ct.c_uint16), ('c', ct.c_uint16), ('d', ct.c_ubyte * 8)]


class _IfRow(ct.Structure):
    # MIB_IF_ROW2, with fixed Windows types (including UTF-16 WCHAR).
    _fields_ = [
        ('luid', ct.c_uint64), ('index', ct.c_uint32), ('guid', _Guid),
        ('alias', ct.c_uint16 * 257), ('description', ct.c_uint16 * 257),
        ('physical_length', ct.c_uint32), ('physical', ct.c_ubyte * 32), ('permanent', ct.c_ubyte * 32),
    ] + [(name, ct.c_uint32) for name in (
        'mtu', 'type', 'tunnel', 'media', 'physical_medium', 'access', 'direction',
    )] + [
        ('flags', ct.c_ubyte), ('oper_status', ct.c_uint32), ('admin_status', ct.c_uint32),
        ('media_state', ct.c_uint32), ('network_guid', _Guid), ('connection_type', ct.c_uint32),
    ] + [(name, ct.c_uint64) for name in (
        'transmit_speed', 'receive_speed', 'received', 'in_unicast', 'in_non_unicast',
        'in_discards', 'in_errors', 'in_unknown', 'in_unicast_bytes', 'in_multicast_bytes',
        'in_broadcast_bytes', 'sent', 'out_unicast', 'out_non_unicast', 'out_discards',
        'out_errors', 'out_unicast_bytes', 'out_multicast_bytes', 'out_broadcast_bytes', 'out_queue',
    )]


class _IfTable(ct.Structure):
    _fields_ = [('count', ct.c_uint32), ('rows', _IfRow * 1)]


def read_interface_counters():
    """Return GUID-token counters, freeing the OS-owned table on every path."""
    if os.name != 'nt':
        return None
    try:
        api = ct.windll.iphlpapi
        api.GetIfTable2.argtypes = [ct.POINTER(ct.POINTER(_IfTable))]
        api.GetIfTable2.restype = ct.c_uint32
        api.FreeMibTable.argtypes = [ct.c_void_p]
        api.FreeMibTable.restype = None
        table = ct.POINTER(_IfTable)()
        if api.GetIfTable2(ct.byref(table)) != 0 or not table:
            return None
        try:
            count = table.contents.count
            if count > 10000:
                return None
            base = ct.addressof(table.contents) + _IfTable.rows.offset
            found = {}
            for index in range(count):
                row = _IfRow.from_address(base + index * ct.sizeof(_IfRow))
                identity = str(uuid.UUID(bytes_le=bytes(row.guid)))
                tag = hashlib.sha256(identity.encode()).hexdigest()[:12]
                found[tag] = {'received': row.received, 'sent': row.sent,
                              'up': row.oper_status == 1, 'luid': row.luid}
            return found
        finally:
            api.FreeMibTable(table)
    except (OSError, AttributeError):
        return None


class InterfaceTraffic:
    def __init__(self, reader=None, clock=None):
        self.reader = read_interface_counters if reader is None else reader
        self.clock = time.monotonic if clock is None else clock
        self.previous = {}

    def sample(self):
        counters = self.reader()
        now = self.clock()
        current, rates = {}, {}
        for tag, row in (counters or {}).items():
            if not row['up']:
                continue
            incoming, outgoing, luid = row['received'], row['sent'], row['luid']
            current[tag] = (now, incoming, outgoing, luid)
            previous = self.previous.get(tag)
            if previous is None:
                continue
            stamp, before_in, before_out, before_luid = previous
            elapsed = now - stamp
            if elapsed <= 0 or luid != before_luid or incoming < before_in or outgoing < before_out:
                continue
            rates[tag] = ((incoming - before_in) / elapsed / 1_000_000,
                          (outgoing - before_out) / elapsed / 1_000_000)
        self.previous = current
        return rates
