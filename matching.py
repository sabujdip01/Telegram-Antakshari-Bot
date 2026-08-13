"""
Fuzzy answer checking so players don't need to type the movie name
with perfect punctuation/case to get credit for a correct or
"partially correct" answer.
"""

import re
from difflib import SequenceMatcher

import config


def _normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def check_answer(user_answer: str, song: dict) -> bool:
    """
    Returns True if user_answer is correct or "partially correct" for
    the given song entry. A guess is accepted if it reasonably matches
    the movie name, the song line, OR any one of the singers (players
    may know a song by any of these), including as a partial/contained
    match.
    """
    guess = _normalize(user_answer)
    if not guess:
        return False

    candidates = [song.get("movie", ""), song.get("song", "")]
    candidates.extend(song.get("singers", []))

    for candidate in candidates:
        target = _normalize(candidate)
        if not target:
            continue
        if guess == target:
            return True
        # Substring matches are only safe once the candidate is long
        # enough that a short guess can't accidentally match it (e.g.
        # a 2-letter singer name like "KK" appearing inside an
        # unrelated sentence).
        if len(target) >= 4 and (guess in target or target in guess):
            return True
        if _ratio(guess, target) >= config.ANSWER_MATCH_THRESHOLD:
            return True
    return False
