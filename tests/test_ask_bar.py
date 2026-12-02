#checks that the ask bar goes through the same routing as speech: a typed line is "heard" by whatever is listening.
#Run: py -3.14 tests/test_ask_bar.py   (no microphone, speakers or AI needed)
import os
import queue
import sys

os.environ["TPLINK_OFF"]="1" #never switch real lights from a test
here=os.path.dirname(os.path.abspath(__file__))
root=os.path.join(here, "..")
sys.path.insert(0, root)
os.chdir(root)
source=open("voice.py", encoding="utf-8").read()
v={"__name__": "voice_test", "__file__": os.path.abspath("voice.py")}
exec(compile(source[:source.index("#main code")], "voice.py", "exec"), v)

said, ran=[], []
v["text_to_speech"]=lambda text, *a, **k: said.append(text)
v["gui_queue"]=queue.Queue()
v["settings"]["offline_wake"]=False
v["settings"]["awake_timeout"]=0
def fake_command(text):
    ran.append(text)
    if v["has_word"](text, "goodbye"):
        v["navi"]=False
    if v["typed_inbox"].empty():
        v["stop_event"].set() #nothing more typed: let the loop end instead of opening the real microphone
v["handle_command"]=fake_command

def run_loop(*lines):
    said.clear(); ran.clear(); v["stop_event"].clear(); v["navi"]=False
    for line in lines:
        v["typed_inbox"].put(line)
    try:
        v["assistant_loop"]()
    except v["StopListening"]:
        pass

def posted(kind):
    out=[]
    while not v["gui_queue"].empty():
        k, value=v["gui_queue"].get()
        if k==kind:
            out.append(value)
    return out

failed=0
def check(name, ok, detail=""):
    global failed
    if not ok:
        failed+=1
        print(f"FAIL {name} {detail}")

#asleep: a typed line runs as a command right away (with or without "navi" in front), and navi stays asleep
run_loop("turn off the kitchen light")
check("asleep command", ran==["turn off the kitchen light"] and not v["navi"], ran)
run_loop("Navi, what time is it")
check("name in front is dropped", ran==["what time is it"], ran)
#typing just the name wakes navi up like saying it: a greeting, then the next lines are commands until goodbye
run_loop("hey navi", "play some jazz", "goodbye")
check("wake by typing", ran==["play some jazz", "goodbye"] and said[:1] and not v["navi"], (ran, said))
#a question navi asks back ("should I send it?") is answered by typing
posted("you")
v["typed_inbox"].put("yes please")
answer=v["hear"]()
check("typed answer to a question", answer=="yes please" and v["said_yes"](answer), answer)
check("typed line isn't shown twice", posted("you")==[], "")
#dictation takes typed lines too
v["typed_inbox"].put("hello there")
check("dictation", v["hear_dictation"]()=="hello there")
#what counts as just the wake word
for text, want in {"navi": True, "Hey Navi!": True, "ok navi": True, "navi play jazz": False, "navigate home": False}.items():
    check(f"wake_only {text!r}", v["wake_only"](text)==want)

#the ask bar itself: it hands the line to the listener (or runs it directly when nothing is listening)
class Entry:
    def __init__(self, text): self.text=text
    def get(self): return self.text
    def delete(self, *a): self.text=""
class FakeGUI:
    def __init__(self, text, worker, state="listening"):
        self.entry, self.worker, self.state, self.lines, self.tasks=Entry(text), worker, state, [], []
    def add_line(self, kind, text): self.lines.append((kind, text))
    def run_task(self, func, *args): self.tasks.append((func, args))
    def update_orb(self): pass
while not v["typed_inbox"].empty():
    v["typed_inbox"].get()
gui=FakeGUI("text mom I'm on my way", worker=object())
v["NaviGUI"].send_text(gui)
check("ask bar queues the line", v["take_typed"]()=="text mom I'm on my way" and gui.lines==[("you", "text mom I'm on my way")], gui.lines)
gui=FakeGUI("weather", worker=object(), state="speaking")
v["NaviGUI"].send_text(gui)
check("busy note", v["take_typed"]()=="weather" and any(k=="system" for k, t in gui.lines), gui.lines)
gui=FakeGUI("weather", worker=None, state="stopped")
v["NaviGUI"].send_text(gui)
check("not listening: runs directly", gui.tasks==[(v["typed_command"], ("weather",))] and v["take_typed"]() is None, gui.tasks)
v["speaking"].set()
gui=FakeGUI("stop", worker=object())
v["NaviGUI"].send_text(gui)
check("typed stop cuts navi off", v["stop_talking"].is_set() and v["take_typed"]() is None)
v["speaking"].clear(); v["stop_talking"].clear()

print("all ask bar checks passed" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
