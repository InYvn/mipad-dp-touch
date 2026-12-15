"""Small, independent size histories for pen alignment and mirror viewports.

The drawing surface uses logical points. A different resolution must neither
inherit nor erase a previous fit, even when the two have the same aspect.
"""

ANGLES = (0, 90, 180, 270)
MAX_SIZES = 8


def valid_size(w, h):
    return all(type(n) is int and 600 <= n <= 8192 for n in (w, h))


def _rows(records, angle, valid):
    if not isinstance(records, dict) or type(angle) is not int or angle not in ANGLES:
        return
    values = records.get(str(angle))
    if not isinstance(values, list) or not values:
        return
    # Accept the initial single-size representation as well.
    if len(values) >= 2 and valid_size(values[0], values[1]):
        values = [values]
    seen = set()
    for item in values[:MAX_SIZES]:
        if not isinstance(item, list) or not valid(item):
            continue
        size = (item[0], item[1])
        if size not in seen:
            seen.add(size)
            yield list(item)


def clean(records, valid):
    result = {}
    for angle in ANGLES:
        rows = list(_rows(records, angle, valid))
        if rows:
            result[str(angle)] = rows
    return result


def lookup(records, screen, valid):
    if screen is not None and valid_size(screen.width, screen.height):
        for row in _rows(records, screen.angle, valid):
            if row[:2] == [screen.width, screen.height]:
                return row[2:]
    return None


def store(records, screen, payload, valid):
    size = [screen.width, screen.height]
    if (type(screen.angle) is not int or screen.angle not in ANGLES or not valid_size(*size)):
        raise ValueError("invalid panel geometry")
    result = clean(records, valid)
    key = str(screen.angle)
    rows = [row for row in result.pop(key, []) if row[:2] != size]
    if payload is not None:
        row = [*size, *payload]
        if not valid(row):
            raise ValueError("invalid panel profile")
        rows.insert(0, row)
    if rows:
        result[key] = rows[:MAX_SIZES]
    return result
