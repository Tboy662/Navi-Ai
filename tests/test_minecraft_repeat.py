#checks which spoken requests minecraft mode takes as "repeat the last request", and how many times. Run: py -3.14 tests/test_minecraft_repeat.py
import os
import re

#voice.py is too heavy to import here, so this runs just the repeat parsing part of it
here=os.path.dirname(os.path.abspath(__file__))
source=open(os.path.join(here, "..", "voice.py"), encoding="utf-8").read()
part=source[source.index("MC_REPEAT_MAX="):source.index("def mc_repeat(chat")]
names={"re": re}
exec(part, names)
mc_repeat_count, MC_REPEAT_SAY, MAX=names["mc_repeat_count"], names["MC_REPEAT_SAY"], names["MC_REPEAT_MAX"]

CASES={
    "again": 1, "Again!": 1, "do that again": 1, "Navi, do it again please": 1, "try that again": 1, "okay do it again": 1,
    "one more time": 1, "once more": 1, "same again": 1, "repeat": 1, "repeat that": 1, "repeat the last command": 1,
    "repeat that 5 times": 5, "repeat it five times": 5, "do that again three more times": 3, "repeat that twice": 2,
    "again 100 times": MAX, "keep doing that": MAX, "keep doing that until I say stop": MAX, "do it on repeat": MAX,
    #not repeats: new requests for the ai
    "do that again but with spruce": None, "repeat after me hello": None, "mine five logs": None, "say that again": None,
    "repeat that 0 times": None, "build it again somewhere else": None,
}

failed=0
for text, want in CASES.items():
    got=mc_repeat_count(text)
    if got!=want:
        failed+=1
        print(f"FAIL {text!r}: got {got}, want {want}")
for text in ["say that again", "what did you say", "Sorry, come again?"]:
    if not MC_REPEAT_SAY.fullmatch(re.sub(r"[^\w\s]", "", text.lower()).strip()):
        failed+=1
        print(f"FAIL {text!r} should repeat the last answer")
print(f"{len(CASES)+3-failed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
