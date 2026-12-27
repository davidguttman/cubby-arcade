"""The entire diagnostic wire format. No filenames, messages, player data or device identifiers."""
import re

EVENTS = frozenset("""
enabled startup hub game web-crash web-refresh
install-start install-failed install-finished remove-start remove-failed remove-finished
no-pulse pulse-returned
js-error js-rejection ui-delay pad-read-error pad-lost pad-returned pad-wait
audio-running audio-suspended audio-interrupted audio-closed audio-stall audio-recovered
trash-open trash-shown trash-confirm trash-cancel trash-wait trash-request trash-done trash-failed
""".split())
LIMIT = 64


def valid_snapshot(value):
    if not isinstance(value, dict) or value.keys() != {'model', 'version', 'events'}:
        return False
    model, version, events = value['model'], value['version'], value['events']
    if model not in ('rg353v', 'rg34xxsp', 'unknown'):
        return False
    if version is not None and not (isinstance(version, str) and re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){2}', version)):
        return False
    if not isinstance(events, list) or len(events) > LIMIT:
        return False
    for item in events:
        if not isinstance(item, list) or len(item) != 4:
            return False
        at, event, area, free = item
        if (type(at) is not int or not 0 <= at <= 4102444800
                or not isinstance(event, str) or event not in EVENTS
                or area not in ('hub', 'game', 'spell-castle', 'adult', 'boot')
                or not (free is None or type(free) is int and 0 <= free <= 65536)):
            return False
    return True
