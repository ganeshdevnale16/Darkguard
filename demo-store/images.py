"""Product images for the DeskNest demo store: studio-style vector renders (no stock photos, no licensing).

Each product has three views: studio shot, close-up and on a desk. Written to public/img/<slug>-<n>.svg."""

DEFS = """<defs>
<radialGradient id="studio" cx="50%" cy="38%" r="75%"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#e4e8ef"/></radialGradient>
<radialGradient id="studio2" cx="50%" cy="40%" r="80%"><stop offset="0" stop-color="#fdf6f0"/><stop offset="1" stop-color="#ead9cb"/></radialGradient>
<radialGradient id="shadow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#0b1220" stop-opacity=".28"/><stop offset="1" stop-color="#0b1220" stop-opacity="0"/></radialGradient>
<linearGradient id="alu" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f4f6f9"/><stop offset=".45" stop-color="#c9d0da"/><stop offset=".55" stop-color="#dde2e9"/><stop offset="1" stop-color="#9aa4b2"/></linearGradient>
<linearGradient id="aluDark" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#aeb6c2"/><stop offset="1" stop-color="#7b8594"/></linearGradient>
<linearGradient id="grey" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5d6675"/><stop offset="1" stop-color="#2f3540"/></linearGradient>
<linearGradient id="black" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3f48"/><stop offset="1" stop-color="#14171c"/></linearGradient>
<linearGradient id="navy" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b5b86"/><stop offset="1" stop-color="#1c2f4a"/></linearGradient>
<linearGradient id="felt" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7d8592"/><stop offset="1" stop-color="#4d5460"/></linearGradient>
<linearGradient id="wood" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c99a6b"/><stop offset="1" stop-color="#9c6f45"/></linearGradient>
<linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#eef1ee"/><stop offset="1" stop-color="#dfe5df"/></linearGradient>
<linearGradient id="screen" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1f3b63"/><stop offset=".6" stop-color="#2f6aa8"/><stop offset="1" stop-color="#7fb6e6"/></linearGradient>
<linearGradient id="orange" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff8a5c"/><stop offset="1" stop-color="#e5532a"/></linearGradient>
<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
</defs>"""


def floor_shadow(cx=400, cy=600, rx=260, ry=26):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#shadow)"/>'


def laptop(x, y, w):
    """Open laptop whose base's front-left corner sits at (x, y), base width w."""
    h = w * 0.62
    return (f'<g><path d="M{x + w * .06} {y - w * .05} L{x + w * .94} {y - w * .05} L{x + w * .86} {y - w * .05 - h} '
            f'L{x + w * .14} {y - w * .05 - h} Z" fill="#20242b"/>'
            f'<path d="M{x + w * .1} {y - w * .08} L{x + w * .9} {y - w * .08} L{x + w * .83} {y - w * .02 - h} '
            f'L{x + w * .17} {y - w * .02 - h} Z" fill="url(#screen)"/>'
            f'<path d="M{x} {y} L{x + w} {y} L{x + w * .94} {y - w * .05} L{x + w * .06} {y - w * .05} Z" fill="url(#alu)"/>'
            f'<rect x="{x + w * .4}" y="{y - w * .018}" width="{w * .2}" height="{w * .012}" rx="3" fill="#aab2bf"/></g>')


# ---------------------------------------------------------------- products (drawn around x=400, floor y=600)
def stand():
    return """<g>
<path d="M210 560 L590 560 L600 575 L200 575 Z" fill="url(#aluDark)"/>
<path d="M250 560 L330 360 L350 360 L275 560 Z" fill="url(#aluDark)"/><path d="M550 560 L470 360 L450 360 L525 560 Z" fill="url(#aluDark)"/>
<path d="M190 430 L610 430 L560 300 L240 300 Z" fill="url(#alu)"/>
<path d="M190 430 L610 430 L612 446 L188 446 Z" fill="#8f99a8"/>
<path d="M200 432 L600 432 L604 418 L196 418 Z" fill="#b8c0cb"/>
<rect x="300" y="350" width="200" height="40" rx="20" fill="#9aa4b2" opacity=".35"/>
<path d="M250 310 L560 310 L548 330 L262 330 Z" fill="url(#shine)"/>
<circle cx="340" cy="360" r="9" fill="#7b8594"/><circle cx="460" cy="360" r="9" fill="#7b8594"/></g>"""


def riser():
    return """<g>
<rect x="150" y="380" width="500" height="34" rx="8" fill="url(#wood)"/>
<rect x="150" y="370" width="500" height="14" rx="6" fill="#d8ad80"/>
<rect x="175" y="414" width="34" height="150" rx="6" fill="url(#black)"/><rect x="591" y="414" width="34" height="150" rx="6" fill="url(#black)"/>
<rect x="240" y="430" width="320" height="70" rx="10" fill="url(#grey)"/><rect x="370" y="460" width="60" height="10" rx="5" fill="#9aa4b2"/>
<rect x="215" y="520" width="370" height="10" rx="5" fill="#2f3540"/>
<path d="M180 372 L620 372" stroke="#fff" stroke-opacity=".5" stroke-width="3"/></g>"""


def dock():
    return """<g>
<path d="M590 470 C680 470 690 560 610 590" stroke="#2f3540" stroke-width="14" fill="none" stroke-linecap="round"/>
<rect x="190" y="400" width="420" height="120" rx="40" fill="url(#grey)"/>
<rect x="200" y="404" width="400" height="30" rx="20" fill="#fff" opacity=".12"/>
<g fill="#1a1e24"><rect x="250" y="450" width="44" height="22" rx="4"/><rect x="310" y="450" width="44" height="22" rx="4"/>
<rect x="370" y="450" width="44" height="22" rx="4"/><rect x="430" y="452" width="56" height="18" rx="3"/>
<rect x="502" y="452" width="40" height="16" rx="8"/></g>
<circle cx="562" cy="430" r="5" fill="#53d1a0"/>
<rect x="600" y="575" width="40" height="26" rx="6" fill="#3a3f48"/></g>"""


def sleeve():
    return """<g>
<rect x="170" y="250" width="460" height="320" rx="44" fill="url(#navy)"/>
<rect x="186" y="266" width="428" height="288" rx="36" fill="none" stroke="#6f8fb7" stroke-width="3" stroke-dasharray="10 8"/>
<path d="M190 300 Q400 250 610 300" stroke="#c4ccd8" stroke-width="7" fill="none"/>
<rect x="590" y="286" width="16" height="44" rx="6" fill="#d9dee6"/>
<rect x="250" y="400" width="300" height="130" rx="22" fill="#2a4466"/>
<rect x="262" y="412" width="276" height="16" rx="8" fill="#fff" opacity=".1"/>
<text x="400" y="485" text-anchor="middle" font-family="Arial" font-weight="700" font-size="26" fill="#9fb5d3">DESKNEST</text></g>"""


def cooler():
    blades = "".join(f'<path d="M0 0 Q30 -40 6 -62 Q-6 -30 0 0" fill="#3a404a" transform="rotate({a})"/>' for a in range(0, 360, 60))
    fan = (f'<circle r="78" fill="#0d1014"/><circle r="74" fill="none" stroke="#3fa9ff" stroke-width="5" opacity=".85"/>{blades}'
           f'<circle r="16" fill="#5d6675"/>')
    return f"""<g>
<path d="M150 520 L650 520 L600 330 L200 330 Z" fill="url(#black)"/>
<path d="M150 520 L650 520 L650 548 L150 548 Z" fill="#0f1216"/>
<path d="M206 340 L594 340 L640 510 L160 510 Z" fill="#20252c"/>
<g opacity=".25" stroke="#6b7482" stroke-width="2">{''.join(f'<line x1="{200 + i * 22}" y1="345" x2="{170 + i * 26}" y2="505"/>' for i in range(18))}</g>
<g transform="translate(310 425) scale(1 .62)">{fan}</g><g transform="translate(490 425) scale(1 .62)">{fan}</g>
<rect x="380" y="525" width="40" height="10" rx="4" fill="#3fa9ff"/></g>"""


def deskmat():
    return """<g>
<path d="M120 520 L680 520 L590 330 L210 330 Z" fill="url(#felt)"/>
<path d="M120 520 L680 520 L680 536 L120 536 Z" fill="#3d434d"/>
<path d="M134 512 L666 512 L582 338 L218 338 Z" fill="none" stroke="#a4abb6" stroke-width="3" stroke-dasharray="9 7"/>
<g opacity=".18" fill="#fff">{dots}</g>
<rect x="470" y="440" width="120" height="50" rx="22" fill="#e8ebf0"/><rect x="470" y="440" width="120" height="16" rx="8" fill="#fff"/></g>""".replace(
        "{dots}", "".join(f'<circle cx="{240 + (i % 14) * 26}" cy="{360 + (i // 14) * 26}" r="1.6"/>' for i in range(84)))


def mouse():
    return """<g>
<path d="M300 560 C250 470 270 330 360 280 C430 240 520 290 520 380 C520 470 500 540 470 560 Z" fill="url(#black)"/>
<path d="M360 290 C420 260 500 300 505 370 L430 370 C420 330 400 305 360 290 Z" fill="#4a515c"/>
<path d="M318 470 C305 420 315 360 350 330" stroke="#fff" stroke-opacity=".25" stroke-width="8" fill="none" stroke-linecap="round"/>
<rect x="440" y="320" width="14" height="40" rx="7" fill="#20252c"/>
<rect x="300" y="556" width="172" height="12" rx="6" fill="#0f1216"/>
<circle cx="485" cy="455" r="6" fill="#53d1a0"/></g>"""


def backpack():
    return """<g>
<path d="M300 220 C300 160 500 160 500 220" stroke="#2f3540" stroke-width="18" fill="none"/>
<rect x="230" y="210" width="340" height="370" rx="90" fill="url(#grey)"/>
<rect x="270" y="380" width="260" height="170" rx="46" fill="#3a414d"/>
<path d="M280 410 Q400 380 520 410" stroke="#9aa4b2" stroke-width="5" fill="none"/>
<path d="M250 260 Q400 220 550 260" stroke="#9aa4b2" stroke-width="5" fill="none"/>
<rect x="380" y="455" width="40" height="40" rx="8" fill="url(#orange)"/>
<rect x="244" y="230" width="20" height="300" rx="10" fill="#fff" opacity=".07"/></g>"""


DRAW = {"stand": stand, "riser": riser, "dock": dock, "sleeve": sleeve, "cooler": cooler, "deskmat": deskmat,
        "mouse": mouse, "backpack": backpack}
WITH_LAPTOP = {"stand": (205, 300, 390), "riser": (215, 368, 370), "cooler": (215, 330, 370), "deskmat": (190, 420, 260)}


def svg(body: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 800" width="800" height="800">{DEFS}{body}</svg>'


def studio(kind: str) -> str:
    extra = ""
    if kind in WITH_LAPTOP and kind != "deskmat":
        x, y, w = WITH_LAPTOP[kind]
        extra = laptop(x, y, w)
    return svg(f'<rect width="800" height="800" fill="url(#studio)"/>{floor_shadow()}{DRAW[kind]()}{extra}')


def closeup(kind: str) -> str:
    return svg(f'<rect width="800" height="800" fill="url(#studio2)"/>'
               f'<g transform="translate(400 420) scale(1.45) translate(-400 -420)">{floor_shadow()}{DRAW[kind]()}</g>')


def lifestyle(kind: str) -> str:
    plant = ('<g transform="translate(640 330)"><rect x="-34" y="60" width="68" height="80" rx="10" fill="#e9e4da"/>'
             '<path d="M0 60 C-60 0 -40 -40 -10 -50 C-20 0 0 30 0 60 M0 60 C50 -10 60 -30 30 -60 C30 0 10 30 0 60" '
             'fill="#5f8f5a"/></g>')
    lamp = '<g><rect x="110" y="250" width="10" height="200" fill="#2f3540"/><path d="M80 250 L150 250 L130 200 L100 200 Z" fill="url(#orange)"/></g>'
    extra = ""
    if kind in WITH_LAPTOP:
        x, y, w = WITH_LAPTOP[kind]
        extra = laptop(x, y, w)
    scene = (f'<rect width="800" height="800" fill="url(#wall)"/><rect x="0" y="470" width="800" height="330" fill="url(#wood)"/>'
             f'<rect x="0" y="462" width="800" height="14" fill="#b68657"/>{plant}{lamp}')
    return svg(f'{scene}<g transform="translate(400 600) scale(.62) translate(-400 -600) translate(0 40)">'
               f'{floor_shadow()}{DRAW[kind]()}{extra}</g>')


VIEWS = (studio, closeup, lifestyle)


def write_all(out_dir) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for kind in DRAW:
        for i, view in enumerate(VIEWS, 1):
            (out_dir / f"{kind}-{i}.svg").write_text(view(kind))
            names.append(f"{kind}-{i}.svg")
    return names
