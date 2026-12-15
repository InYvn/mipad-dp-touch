"""Device-stage vectors for the Refined V4 workbench.

The right half (tablet, cable, pen) is shared. The left half is drawn per
Mac family so a Mac mini is not shown as a laptop: MacBook keeps the open
notebook, desktops get an external display plus the matching chassis.
"""

# ---------------------------------------------------------------------------
# Shared paint servers
_DEFS = '''<defs>
    <linearGradient id="aluminum" x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="#d2d5da" />
      <stop offset=".47" stop-color="#aaaeb6" />
      <stop offset="1" stop-color="#80858f" />
    </linearGradient>
    <linearGradient id="bezel" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#535862" />
      <stop offset=".25" stop-color="#272b32" />
      <stop offset="1" stop-color="#13161c" />
    </linearGradient>
    <linearGradient id="wall" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#b9c6dc" />
      <stop offset=".48" stop-color="#e3e8f0" />
      <stop offset="1" stop-color="#e7b8a6" />
    </linearGradient>
    <linearGradient id="wall2" x1="0" y1="0" x2=".8" y2="1">
      <stop stop-color="#e3ebf3" />
      <stop offset="1" stop-color="#ccd5e7" />
    </linearGradient>
    <linearGradient id="paper" x1="0" y1="0" x2=".6" y2="1">
      <stop stop-color="#fefefe" />
      <stop offset="1" stop-color="#edf0f3" />
    </linearGradient>
    <linearGradient id="penmetal" x1="0" y1="0" x2="1" y2="0">
      <stop stop-color="#545962" />
      <stop offset=".42" stop-color="#c2c5cb" />
      <stop offset="1" stop-color="#626873" />
    </linearGradient>
    <linearGradient id="offscreen" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#303641" />
      <stop offset="1" stop-color="#171a20" />
    </linearGradient>
    <pattern id="dots" width="12" height="12" patternUnits="userSpaceOnUse">
      <circle cx="6" cy="6" r=".65" fill="#91a1b5" opacity=".55" />
    </pattern>
    <filter id="shadow" x="-30%" y="-30%" width="160%" height="170%">
      <feDropShadow dx="0" dy="10" stdDeviation="9" flood-color="#141c2e" flood-opacity=".15" />
    </filter>
    <filter id="ground" x="-30%" y="-200%" width="160%" height="500%">
      <feGaussianBlur stdDeviation="9" />
    </filter>
    <clipPath id="macclip">
      <rect x="83" y="39" width="346" height="199" rx="5" />
    </clipPath>
    <clipPath id="padclip">
      <rect x="563" y="45" width="320" height="201" rx="6" />
    </clipPath>
  </defs>'''

# ---------------------------------------------------------------------------
# MacBook: the original open notebook
_BOOK = '''<ellipse cx="257" cy="274" rx="191" ry="10" fill="#1c273b" opacity=".14" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <rect x="75" y="31" width="362" height="215" rx="11" fill="url(#bezel)" stroke="#777d87" stroke-width=".7" />
    <rect x="77" y="33" width="358" height="211" rx="9" fill="#1b1d23" />
    <rect x="83" y="39" width="346" height="199" rx="5" fill="url(#wall)" />
    <g clip-path="url(#macclip)">
      <path d="M68 181 C147 71 234 219 322 111 S421 54 441 80 V246 H68Z" fill="#f4f4f7" opacity=".58" />
      <path d="M66 219 C138 130 259 233 341 162 S417 160 447 132 V247 H66Z" fill="#7186a6" opacity=".28" />
      <path d="M83 39 H429 V50 H83Z" fill="#f3f4f6" opacity=".55" />
      <path d="M99 44h26m5 0h18m5 0h20" stroke="#636d7c" stroke-width="1.5" opacity=".55" />
      <path d="M389 44h31" stroke="#636d7c" stroke-width="1.5" opacity=".55" />
      <g transform="translate(130 67)">
        <rect x="0" y="3" width="250" height="146" rx="7" fill="#38445c" opacity=".12" />
        <rect width="250" height="146" rx="7" fill="#f8f9fb" />
        <path d="M7 0H243Q250 0 250 7V20H0V7Q0 0 7 0" fill="#e9ebef" />
        <circle cx="12" cy="10" r="2.2" fill="#e6a29a" />
        <circle cx="20" cy="10" r="2.2" fill="#dfc18a" />
        <circle cx="28" cy="10" r="2.2" fill="#98baa7" />
        <rect x="8" y="28" width="63" height="110" rx="4" fill="#eceef2" />
        <rect x="14" y="34" width="51" height="14" rx="3" fill="#d8dde7" />
        <path d="M19 41H56M19 60H52M19 75H57M19 90H49" stroke="#9ca8ba" stroke-width="2" stroke-linecap="round" />
        <rect x="85" y="30" width="75" height="5" rx="2.5" fill="#758195" />
        <rect x="85" y="42" width="147" height="3" rx="1.5" fill="#c9d0dc" />
        <rect x="85" y="57" width="147" height="58" rx="5" fill="url(#wall2)" />
        <path d="M92 102 Q124 62 158 94 T224 68" stroke="#f8fafc" fill="none" stroke-width="12" opacity=".6" />
        <path d="M85 126H170M85 133H209" stroke="#b4becd" stroke-width="2" stroke-linecap="round" />
      </g>
      <rect x="203" y="224" width="106" height="10" rx="5" fill="#f6f7f9" opacity=".56" />
      <rect x="207" y="226" width="9" height="6" rx="2" fill="#6f8fb8" />
      <rect x="221" y="226" width="9" height="6" rx="2" fill="#7ba49b" />
      <rect x="235" y="226" width="9" height="6" rx="2" fill="#d6a27f" />
      <rect x="249" y="226" width="9" height="6" rx="2" fill="#a29db9" />
      <rect x="263" y="226" width="9" height="6" rx="2" fill="#d2b0a5" />
      <rect x="277" y="226" width="9" height="6" rx="2" fill="#8ca3c4" />
      <rect x="291" y="226" width="9" height="6" rx="2" fill="#aaaab6" />
    </g>
    <path d="M76 246H436L465 258Q468 263 450 265H62Q44 263 47 258Z" fill="url(#aluminum)" stroke="#858b94" stroke-width=".6" />
    <path d="M47 258H465" stroke="#e1e3e6" stroke-width=".7" />
    <path d="M197 248H315L318 256H194Z" fill="#504d52" stroke="#2c2b30" stroke-width=".7" />
    <circle cx="256" cy="35.5" r="1.1" fill="#606672" />
  </g>'''

# ---------------------------------------------------------------------------
# Mac mini / Mac Studio / Mac Pro are headless: the tablet can be their only
# display, so draw the chassis alone with the cable leaving its own port.

# Mac mini (M4): 12.7 x 12.7 x 4.97 cm -> front is ~2.55:1, not a bar.
# The vent is a strip under the body edge, never a band on the face.
_MINI = '''<ellipse cx="250" cy="266" rx="132" ry="8" fill="#1c273b" opacity=".13" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <path d="M164 190 L176 184 H324 L336 190 Z" fill="#d9dbdf" stroke="#8a9098" stroke-width=".6" />
    <rect x="152" y="190" width="196" height="64" rx="3" fill="url(#aluminum)" stroke="#8a9098" stroke-width=".7" />
    <rect x="191.5" y="225.5" width="4.2" height="13.1" rx="2.1" fill="#151618" />
    <rect x="214.4" y="225.5" width="4.2" height="13.1" rx="2.1" fill="#151618" />
    <path d="M193.6 228v8M216.5 228v8" stroke="#545356" stroke-width="1" stroke-linecap="round" />
    <circle cx="287" cy="232" r="1.4" fill="#f7f7f8" />
    <circle cx="305" cy="232" r="3.1" fill="#111215" />
    <path d="M164 254 H336 L330 261 H170 Z" fill="#2b2d31" />
    <path d="M182 256v4M196 256v4M210 256v4M224 256v4M238 256v4M252 256v4M266 256v4M280 256v4M294 256v4M308 256v4M322 256v4" stroke="#4a4d52" stroke-width="1.2" opacity=".8" />
  </g>'''

# Mac Studio: 19.7 x 19.7 x 9.5 cm -> front is ~2.07:1, clean face.
_STUDIO = '''<ellipse cx="250" cy="266" rx="185" ry="8" fill="#1c273b" opacity=".13" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <path d="M114 118 L126 108 H374 L386 118 Z" fill="#d9dbdf" stroke="#8a9098" stroke-width=".6" />
    <rect x="100" y="118" width="300" height="140" rx="22" fill="url(#aluminum)" stroke="#8a9098" stroke-width=".7" />
    <rect x="100" y="120" width="300" height="24" rx="12" fill="#e6e8ea" opacity=".5" />
    <rect x="140" y="176" width="9" height="22" rx="4.5" fill="#26282d" />
    <rect x="161" y="176" width="9" height="22" rx="4.5" fill="#26282d" />
    <rect x="186" y="185" width="66" height="7" rx="3.5" fill="#26282d" />
    <circle cx="374" cy="187" r="2.6" fill="#f7f7f8" stroke="#c9ccd0" stroke-width=".5" />
    <path d="M116 252 H384" stroke="#9aa0a8" stroke-width="1.2" opacity=".45" />
  </g>'''

# Mac Pro: tower only, grille front; no monitor.
_PRO = '''<ellipse cx="260" cy="272" rx="120" ry="9" fill="#1c273b" opacity=".13" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <rect x="204" y="14" width="104" height="244" rx="12" fill="url(#aluminum)" stroke="#858b94" stroke-width=".7" />
    <rect x="204" y="16" width="104" height="26" rx="11" fill="#e3e5e8" opacity=".5" />
    <g fill="#8f959d" opacity=".55">
      <circle cx="224" cy="60" r="7.5" /><circle cx="246" cy="60" r="7.5" /><circle cx="268" cy="60" r="7.5" /><circle cx="290" cy="60" r="7.5" />
      <circle cx="224" cy="84" r="7.5" /><circle cx="246" cy="84" r="7.5" /><circle cx="268" cy="84" r="7.5" /><circle cx="290" cy="84" r="7.5" />
      <circle cx="224" cy="108" r="7.5" /><circle cx="246" cy="108" r="7.5" /><circle cx="268" cy="108" r="7.5" /><circle cx="290" cy="108" r="7.5" />
      <circle cx="224" cy="132" r="7.5" /><circle cx="246" cy="132" r="7.5" /><circle cx="268" cy="132" r="7.5" /><circle cx="290" cy="132" r="7.5" />
      <circle cx="224" cy="156" r="7.5" /><circle cx="246" cy="156" r="7.5" /><circle cx="268" cy="156" r="7.5" /><circle cx="290" cy="156" r="7.5" />
      <circle cx="224" cy="180" r="7.5" /><circle cx="246" cy="180" r="7.5" /><circle cx="268" cy="180" r="7.5" /><circle cx="290" cy="180" r="7.5" />
      <circle cx="224" cy="204" r="7.5" /><circle cx="246" cy="204" r="7.5" /><circle cx="268" cy="204" r="7.5" /><circle cx="290" cy="204" r="7.5" />
      <circle cx="224" cy="228" r="7.5" /><circle cx="246" cy="228" r="7.5" /><circle cx="268" cy="228" r="7.5" /><circle cx="290" cy="228" r="7.5" />
    </g>
    <rect x="204" y="246" width="104" height="12" rx="4" fill="#9aa0a8" />
  </g>'''

# iMac: one piece, chin and stand, no separate host.
_IMAC = '''<ellipse cx="252" cy="280" rx="190" ry="10" fill="#1c273b" opacity=".14" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <rect x="78" y="24" width="330" height="216" rx="12" fill="url(#aluminum)" stroke="#858b94" stroke-width=".7" />
    <rect x="84" y="30" width="318" height="176" rx="5" fill="url(#bezel)" />
    <rect x="89" y="35" width="308" height="166" rx="3" fill="url(#wall)" />
    <path d="M74 128 C140 42 214 154 282 78 S346 58 372 80 V201 H74Z" fill="#f4f4f7" opacity=".42" />
    <path d="M74 172 C136 100 232 180 306 126 S356 134 380 108 V201 H74Z" fill="#7186a6" opacity=".2" />
    <rect x="89" y="35" width="308" height="11" fill="#f5f6f8" opacity=".5" />
    <circle cx="97" cy="40.5" r="1.6" fill="#66707e" />
    <rect x="100" y="60" width="112" height="6" rx="3" fill="#8d99a9" opacity=".75" />
    <rect x="100" y="74" width="160" height="4" rx="2" fill="#aeb8c6" opacity=".65" />
    <rect x="100" y="88" width="86" height="42" rx="5" fill="#f8fafc" opacity=".8" />
    <rect x="194" y="88" width="168" height="42" rx="5" fill="#f8fafc" opacity=".55" />
    <path d="M206 206H280V224H206Z" fill="#c9ccd1" opacity=".55" />
    <path d="M214 224 L204 258 H282 L272 224Z" fill="url(#aluminum)" stroke="#858b94" stroke-width=".6" />
    <rect x="184" y="258" width="118" height="8" rx="4" fill="url(#aluminum)" stroke="#858b94" stroke-width=".5" />
    <circle cx="243" cy="240" r="1.4" fill="#7c828b" />
  </g>'''

_BODIES = {
    "MacBook": (_BOOK, 256.0, 443.0, 215.0),
    "Mac mini": (_MINI, 250.0, 348.0, 218.0),
    "Mac Studio": (_STUDIO, 250.0, 400.0, 190.0),
    "iMac": (_IMAC, 250.0, 408.0, 215.0),
    "Mac Pro": (_PRO, 256.0, 308.0, 190.0),
    "Mac": (_BOOK, 256.0, 443.0, 215.0),
}
HOST_CENTER = {k: v[1] for k, v in _BODIES.items()}


def _cable(x, y):
    """S-shaped link from the host port to the tablet's port at (552, 217)."""
    d = "M%g %g C%g %g 494 %g 552 217" % (x, y, x + 47, y + 25, y + 16)
    # Cubic midpoint, so the online dot sits on the wire for every host.
    mx = (x + 3 * (x + 47) + 3 * 494 + 552) / 8.0
    my = (y + 3 * (y + 25) + 3 * (y + 16) + 217) / 8.0
    return ('<path d="%s" fill="none" stroke="#8f969e" stroke-width="3" '
            'stroke-linecap="round" opacity=".35" stroke-dasharray="4 6" />'
            '<g class="cable-online" opacity="@DISPLAY@">'
            '<path d="%s" fill="none" stroke="#8d959f" stroke-width="3" stroke-linecap="round" />'
            '<path d="%s" fill="none" stroke="#b4bcc5" stroke-width="1" stroke-linecap="round" />'
            '<rect x="%g" y="%g" width="10" height="10" rx="2.5" fill="#727983" />'
            '<rect x="546" y="212" width="10" height="10" rx="2.5" fill="#727983" />'
            '</g>'
            '<g class="signal" opacity="@DISPLAY@">'
            '<circle cx="%g" cy="%g" r="6" fill="#f3f7f8" />'
            '<circle cx="%g" cy="%g" r="3.4" fill="#50a19e" />'
            '</g>'
            % (d, d, d, x - 4, y - 5, mx, my, mx, my))


_TABLET = '''<ellipse cx="721" cy="270" rx="156" ry="10" fill="#1c273b" opacity=".13" filter="url(#ground)" />
  <g filter="url(#shadow)">
    <rect x="552" y="34" width="342" height="223" rx="15" fill="url(#bezel)" stroke="#828894" stroke-width=".8" />
    <rect x="554" y="36" width="338" height="219" rx="13" fill="#21242b" />
    <rect x="563" y="45" width="320" height="201" rx="6" fill="url(#paper)" />
    <g clip-path="url(#padclip)">
      <rect class="screen-grid" x="563" y="45" width="320" height="201" fill="url(#dots)" />
      <g opacity=".65">
        <rect x="576" y="55" width="46" height="4" rx="2" fill="#909aa9" />
        <rect x="834" y="55" width="34" height="4" rx="2" fill="#a2acba" />
      </g>
      <rect class="tablet-off" x="563" y="45" width="320" height="201" rx="6" fill="url(#offscreen)" opacity="@OFF@" />
      <g id="touch-mark" class="inkmark" opacity="@TOUCH@">
        <circle cx="804" cy="143" r="41" fill="#60bbca" opacity=".07" />
        <circle cx="804" cy="143" r="36" stroke="#3999aa" stroke-width="1.3" opacity=".27" fill="none" />
        <circle cx="804" cy="143" r="24" stroke="#3999aa" stroke-width="1.5" opacity=".5" fill="none" />
        <circle cx="804" cy="143" r="12" stroke="#3999aa" stroke-width="1.7" opacity=".8" fill="none" />
        <circle cx="804" cy="143" r="4" fill="#3999aa" />
      </g>
      <g id="pen-stroke" class="inkmark" opacity="@PEN@">
        <path d="M594 192 C620 147 633 184 653 154 S681 112 696 145" stroke="#be7463" stroke-width="3.2" fill="none" stroke-linecap="round" />
        <path d="M594 192 C620 147 633 184 653 154" stroke="#d99a88" stroke-width="1.2" fill="none" stroke-linecap="round" opacity=".7" />
      </g>
      <rect x="686" y="237" width="74" height="3" rx="1.5" fill="#8a96a5" opacity=".5" />
    </g>
    <circle cx="723" cy="39.5" r="1.4" fill="#5a6374" />
    <path d="M894 73v19" stroke="#6a707b" stroke-width="1.4" stroke-linecap="round" />
  </g>'''

_PEN = '''<g id="pen-device" class="inkmark" transform="translate(696 145) rotate(27)" opacity="@PEN@">
    <path d="M-2 0L-5 -12V-93Q-5 -100 0 -100Q5 -100 5 -93V-12L2 0Z" fill="url(#penmetal)" stroke="#555c66" stroke-width=".5" />
    <path d="M-2 0L-3 -7H3L0 2Z" fill="#414650" />
    <path d="M-3 -17H3" stroke="#747b87" stroke-width="1" />
  </g>'''


def svg_for(family="MacBook"):
    body, _center, cable_x, cable_y = _BODIES.get(family, _BODIES["Mac"])
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 310" '
            'width="960" height="310">' + _DEFS + body + _cable(cable_x, cable_y)
            + _TABLET + _PEN + '</svg>')


# Backwards-compatible default used by older callers/tests.
SVG = svg_for("MacBook")
