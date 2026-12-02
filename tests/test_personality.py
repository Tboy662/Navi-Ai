#checks which personality a spoken request picks, and the custom descriptions it hears. Run: py -3.14 tests/test_personality.py
import os
import re

#voice.py is too heavy to import here, so this runs just the personality part of it
here=os.path.dirname(os.path.abspath(__file__))
source=open(os.path.join(here, "..", "voice.py"), encoding="utf-8").read()
part=source[source.index("PERSONALITIES={"):source.index("VOICES={")]
names={"re": re}
exec(part, names)
request, PERSONALITIES=names["personality_request"], names["PERSONALITIES"]

CASES={ #what was said -> (personality, custom description)
    "change your personality to pirate": ("pirate", ""), "be a pirate": ("pirate", ""),
    "switch your personality to witty": ("witty", ""), "make your personality sarcastic": ("witty", ""),
    "personality funny": ("witty", ""), "set personality to formal": ("butler", ""), "be a butler": ("butler", ""),
    "change your personality back to normal": ("classic", ""), "use the default personality": ("classic", ""),
    "set your personality to the default one": ("classic", ""), "change your personality to a pirate please": ("pirate", ""),
    "personality: classic": ("classic", ""), "be more chill": ("chill", ""), "laid-back personality please": ("chill", ""),
    "be cheerful": ("cheerful", ""), "coach personality": ("coach", ""), "be motivational": ("coach", ""),
    "use my custom personality": ("custom", ""),
    "set your personality to a grumpy wizard who secretly cares": ("custom", "grumpy wizard who secretly cares"),
    "make your personality be like a surfer dude.": ("custom", "surfer dude"),
    "change your personality to short answers and lots of puns": ("custom", "short answers and lots of puns"),
    "change your personality to a happy dog that loves bones": ("custom", "happy dog that loves bones"),
    "what's your personality": (None, ""), "personality": (None, ""), "which personality are you using": (None, ""),
}

failed=0
for text, want in CASES.items():
    got=request(text)
    if got!=want:
        failed+=1
        print(f"FAIL {text!r}: got {got}, want {want}")
for key, (name, about, style, line) in PERSONALITIES.items():
    if not name or not about or not line or (key not in ("classic", "custom")) != bool(style):
        failed+=1
        print(f"FAIL {key} is missing a name, description, line or instructions")
    if re.search(r"\bnavi\b", line, re.I):
        failed+=1
        print(f"FAIL {key}'s line says the wake word")
total=len(CASES)+2*len(PERSONALITIES)
print(f"{total-failed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
