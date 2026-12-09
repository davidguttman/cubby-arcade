"""Native host identity shared by current and legacy update payloads."""

def host_profile(model_path='/proc/device-tree/model'):
    """Only known device-tree identities select physical-host policy."""
    from pathlib import Path
    try:
        model = Path(model_path).read_bytes().rstrip(b'\0').decode('ascii')
    except (OSError, UnicodeError):
        return None
    return {'Anbernic RG353V': 'rg353v', 'Anbernic RG34XX-SP': 'rg34xxsp'}.get(model)
