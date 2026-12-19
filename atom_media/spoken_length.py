"""How long the voice takes to say a sentence, with the figures counted.

The director writes 10 to 15 words for a scene, and counting words is not enough: the voice takes 1.5 to 2 s to read a figure ("2027", "40%"). Measured on the voice of a real
production (five scenes of 12 to 14 words): the scenes without figures lasted 0.34 to 0.38 s a word, the one with "5%" 6.6 s, and the one with "2027" and "40%" 7.8 s. A scene
whose sentence is said in more than the quality policy allows is refused after the person approved; this estimate refuses it before."""
from __future__ import annotations

import re

SECONDS_PER_WORD = 0.36
SECONDS_PER_FIGURE = 1.6  # a number said in words ("twenty twenty-seven", "forty")
SECONDS_PER_PERCENT = 0.5  # and the word "percent" after it
FIGURE = re.compile(r"\d[\d.,]*")


def estimate(text: str) -> float:
    """The seconds that the voice takes to say `text`."""
    seconds = 0.0
    for token in text.split():
        figures = FIGURE.findall(token)
        if figures:
            seconds += SECONDS_PER_FIGURE * len(figures) + (SECONDS_PER_PERCENT if "%" in token else 0.0)
        else:
            seconds += SECONDS_PER_WORD
    return round(seconds, 2)
