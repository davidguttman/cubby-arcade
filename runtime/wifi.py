"""Read the kernel's Wi-Fi link state; joined to a network, not proof of internet."""
from pathlib import Path


def read_wifi(root=Path('/sys/class/net')):
    try:
        interfaces = sorted(root.iterdir())
    except OSError:
        return {'available': False}
    found = False
    for interface in interfaces:
        try:
            if not ((interface / 'wireless').exists() or (interface / 'phy80211').exists()):
                continue
            state = (interface / 'operstate').read_text().strip()
        except OSError:
            continue
        if state == 'up':
            return {'available': True, 'connected': True}
        # "unknown" is a driver that doesn't report; don't call that disconnected.
        found = found or state in {'down', 'dormant', 'lowerlayerdown', 'notpresent'}
    return {'available': True, 'connected': False} if found else {'available': False}
