#!/usr/bin/env python3
"""Host-family mapping and per-family stage art, without real hardware."""
import sys
from pathlib import Path

import AppKit as A
from Foundation import NSData

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_host as H
import dptouch_workbench_art as ART

CASES = {
    'Mac16,10': 'Mac mini',
    'Mac16,11': 'Mac mini',
    'Macmini9,1': 'Mac mini',
    'Mac14,13': 'Mac Studio',
    'Mac13,1': 'Mac Studio',
    'Mac14,5': 'MacBook',
    'MacBookPro18,3': 'MacBook',
    'Mac15,12': 'MacBook',
    'Mac15,4': 'iMac',
    'iMac21,1': 'iMac',
    'Mac14,8': 'Mac Pro',
}
for model, want in CASES.items():
    got = H.family_for_model(model)
    assert got == want, (model, got, want)
assert H.family_for_model('Mac99,99') is None
assert H.family() in H.FAMILIES, H.family()
assert H.label() == ('此 Mac' if H.family() == 'Mac' else H.family())

A.NSApplication.sharedApplication()
for fam in ('MacBook', 'Mac mini', 'Mac Studio', 'iMac', 'Mac Pro'):
    svg = ART.svg_for(fam)
    data = svg.encode('utf-8')
    img = A.NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
    assert img is not None and img.size().width == 960 and img.size().height == 310, fam
    for tok in ('@DISPLAY@', '@OFF@', '@TOUCH@', '@PEN@'):
        svg = svg.replace(tok, '1')
    assert '@' not in svg, fam
print('PASS: host family mapping, labels and five stage illustrations')
