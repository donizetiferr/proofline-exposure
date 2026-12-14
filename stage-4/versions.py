"""Comparable, hashable version keys. Original spellings stay in records."""
from functools import lru_cache
import re

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
N = r"(?:0|[1-9][0-9]{0,8})"
TRIPLE = rf"({N})\.({N})\.({N})"
IDENTS = r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
WREN = re.compile(rf"{TRIPLE}(?:-({IDENTS}))?(?:\+{IDENTS})?")
HERON = re.compile(rf"(?:({N})!)?({N}(?:\.{N}){{0,4}})(?:(a|b|rc|\.post|\.dev)({N}))?")
CRANE = re.compile(rf"(?:({N}):)?([0-9][A-Za-z0-9.+~]*)(?:-([A-Za-z0-9.+~]+))?")
ORDER = {"~": -1, ".": 128, "+": 129}


def crane_part(text):
    # A zero terminator sorts after tilde and before letters, including
    # when one part ends while the next run of the other starts with '~'.
    result = []
    for letters, digits in re.findall(r"([^0-9]*)([0-9]*)", text):
        if len(digits) > 9:
            raise ValueError()
        chars = tuple(ORDER.get(c, ord(c)) for c in letters) + (0,)
        result.append((chars, int(digits or 0)))
    return tuple(result)


@lru_cache(32768)
def version(eco, text):
    if type(text) is not str or len(text) > 64:
        raise ValueError()
    if eco == "plain" and (m := re.fullmatch(TRIPLE, text)):
        return tuple(map(int, m.groups()))
    if eco == "wren" and (m := WREN.fullmatch(text)):
        pre = []
        for part in m[4].split(".") if m[4] else ():
            if part.isdigit():
                if not re.fullmatch(N, part):
                    raise ValueError()
                pre.append((1, int(part)))
            else:
                pre.append((0, part))
        return (*map(int, m.groups()[:3]), not pre, tuple(pre))
    if eco == "heron" and (m := HERON.fullmatch(text)):
        release = tuple(map(int, m[2].split(".")))
        suffix = (".dev", "a", "b", "rc", None, ".post").index(m[3])
        return int(m[1] or 0), release + (0,) * (5-len(release)), suffix, int(m[4] or 0)
    if eco == "crane" and (m := CRANE.fullmatch(text)):
        return int(m[1] or 0), crane_part(m[2]), crane_part(m[3] or "0")
    raise ValueError()
