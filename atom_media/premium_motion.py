"""The premium motion kit: one lead move per scene, drawn on the single timeline of the composition.

A composition profile turns it on with `layout.motion_kit`. The move follows from what the scene holds, so that no scene gets two
moves that compete, and every figure is shown with its final value: a number that counts up would show figures the source never stated.
Every tween is on the paused timeline, so that any frame can be sought.
"""

from __future__ import annotations

KIT = "premium-1"

CSS = """
.kit .headline .w{display:inline-block}
.kit .metric{position:relative;overflow:hidden}
.kit .metric .rule{position:absolute;left:72px;top:44px;width:200px;height:8px;border-radius:4px;background:var(--accent);transform-origin:left}
.kit .leak{position:absolute;inset:-20%;z-index:3;pointer-events:none;opacity:0;mix-blend-mode:screen;background:linear-gradient(105deg,transparent 40%,color-mix(in srgb,var(--highlight),transparent 45%) 50%,transparent 60%)}
"""


def words(headline: str) -> str:
    """Each word of an escaped headline in its own box, so that the words can come in one after the other."""
    return " ".join(f'<span class="w">{word}</span>' for word in headline.split())


def lead_move(layout: str, *, has_metric: bool, steps: int) -> str:
    """What the eye should follow in a scene."""
    if has_metric:
        return "figure"
    if steps:
        return "steps"
    if layout == "closing-frame":
        return "settle"
    return "headline"


def moves(index: int, move: str, start: float, seconds: float, *, steps: int = 0) -> list[str]:
    """The tweens of one scene, as lines of JavaScript on the timeline `tl`."""
    scene = f"#scene-{index}"
    lines: list[str] = []
    if move == "figure":
        lines.append(f"tl.fromTo('{scene} .metric .rule',{{scaleX:0}},{{scaleX:1,duration:.5,ease:'power3.inOut'}},{start + .15:.4f});")
        lines.append(f"tl.fromTo('{scene} .metric strong',{{clipPath:'inset(100% 0 0 0)',y:60}},{{clipPath:'inset(0% 0 0 0)',y:0,duration:.7,ease:'expo.out'}},{start + .25:.4f});")
        lines.append(f"tl.fromTo('{scene} .metric span',{{autoAlpha:0,y:24}},{{autoAlpha:1,y:0,duration:.45,ease:'power3.out'}},{start + .65:.4f});")
    elif move == "steps":
        # The steps arrive over the first two thirds of the scene, at the pace of the narration, and then all stay readable.
        gap = seconds * .6 / max(1, steps)
        for step in range(steps):
            lines.append(f"tl.fromTo('{scene} .steps li:nth-child({step + 1})',{{autoAlpha:0,x:-48}},{{autoAlpha:1,x:0,duration:.45,ease:'power3.out'}},{start + .2 + gap * step:.4f});")
    else:
        # The opening line is what stops a viewer: every word is readable from the first frame and only settles into place.
        alpha, rise = (.85, 14) if index == 0 else (0, 55)
        lines.append(f"tl.fromTo('{scene} .headline .w',{{autoAlpha:{alpha},yPercent:{rise}}},{{autoAlpha:1,yPercent:0,duration:.55,stagger:.07,ease:'expo.out'}},{start + (0 if index == 0 else .1):.4f});")
        if move == "settle":
            lines.append(f"tl.fromTo('{scene} .image-layer',{{scale:1.05}},{{scale:1,duration:{min(1.2, seconds):.4f},ease:'power2.out'}},{start:.4f});")
    if index == 0:  # one light sweep in the whole video, on the opening
        lines.append(f"tl.fromTo('{scene} .leak',{{xPercent:-60,opacity:.7}},{{xPercent:60,opacity:0,duration:1.1,ease:'power2.inOut',immediateRender:false}},{start + .1:.4f});")
    return lines
