"""Address visibility shared by Studio and device rendering."""

from ipaddress import ip_address


def is_network_graph(widget):
    source = str(widget.get('source', ''))
    return widget.get('kind') == 'SPARKLINE' and (source in ('NET DOWN', 'NET UP') or
        source.startswith('/NET/INTERFACE/') and source.rsplit('/', 1)[-1] in ('IN', 'OUT'))


def graph_footer_parts(widget):
    """Return only the identity details enabled for this widget."""
    show_name = widget.get('show_interface_name', True)
    show_ip = widget.get('show_ip_address', True)
    name = str(widget.get('network_name') or '') if show_name else ''
    address = str(widget.get('network_address') or '—')
    if str(widget.get('source', '')) in ('NET DOWN', 'NET UP'):
        details = []
        for line in address.splitlines():
            interface, separator, ips = line.rpartition(': ')
            if separator:
                if show_name or show_ip:
                    details.append(line if show_name and show_ip else interface if show_name else ips)
            elif show_ip:
                details.append(line)
        return name, '\n'.join(details)
    return name, address if show_ip else ''


def interface_contexts(fields, values):
    """Resolve identity by the stable source prefix, never by address or name."""
    contexts = {}
    for item in fields:
        field = getattr(item, 'field', item)
        source = field.source
        if source.startswith('/NET/INTERFACE/') and source.endswith('/IP'):
            contexts[source.removesuffix('/IP')] = (
                field.label.removesuffix(' IP'), values.get(source, '—'))
    return contexts


def graph_identity(widget, values, contexts=None):
    source = str(widget.get('source', ''))
    if widget.get('kind') == 'SPARKLINE':
        if source in ('NET DOWN', 'NET UP'):
            summary = values.get('NETWORK INTERFACES', '—')
            # Aggregate counters cover all adapters, not a single default route.
            active = [line for line in summary.splitlines() if '[UP]: ' in line]
            addresses = '\n'.join(line.replace(' [UP]: ', ': ') for line in active) or summary
            return {'network_name': 'ALL INTERFACES', 'network_address': addresses}
        prefix, _, direction = source.rpartition('/')
        if prefix.startswith('/NET/INTERFACE/') and direction in ('IN', 'OUT'):
            fallback = str(widget.get('label') or 'INTERFACE').removesuffix(' IN / OUT').removesuffix(' IN').removesuffix(' OUT')
            name, address = (contexts or {}).get(prefix, (fallback, values.get(prefix + '/IP', '—')))
            return {'network_name': name, 'network_address': address}
    # Retargeting or changing the widget style must not leave an old identity.
    return {key: '' for key in ('network_name', 'network_address') if key in widget}


def address_text(value, source, include_ipv6=False):
    if include_ipv6:
        return value
    source = source.upper()
    summary = source == 'NETWORK INTERFACES'
    if not summary and not (source.startswith('/NET/INTERFACE/') and source.endswith('/IP')):
        return value
    lines = []
    for line in value.splitlines():
        prefix, separator, addresses = line.rpartition(']: ') if summary else ('', '', line)
        # Preserve statuses, unavailable readings and other non-address text.
        if summary and not separator:
            lines.append(line)
            continue
        shown = []
        for address in addresses.split(', ') if summary else [addresses]:
            try:
                version = ip_address(address).version
            except ValueError:
                shown.append(address)
            else:
                if version == 4:
                    shown.append(address)
        if summary:
            lines.append(prefix + separator + (', '.join(shown) or 'NO IPV4 ADDRESS'))
        else:
            lines.extend(shown)
    if not summary and not any(line and not line.startswith('[') for line in lines):
        lines.insert(0, 'NO IPV4 ADDRESS')
    return '\n'.join(lines)
