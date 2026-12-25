#checks the links between modes: what "when ... do ..." means, when links run, and live build progress from a pretend
#minecraft. Run: py -3.14 tests/test_modes.py   (no microphone, speakers, game or video needed)
import json
import os
import queue
import socketserver
import sys
import tempfile
import threading
import time

os.environ["TPLINK_OFF"]="1" #never switch real lights from a test
here=os.path.dirname(os.path.abspath(__file__))
root=os.path.join(here, "..")
sys.path.insert(0, root)
os.chdir(root)
import modes

failed=0
def check(name, ok, detail=""):
    global failed
    if not ok:
        failed+=1
        print(f"FAIL {name} {detail}")

#what's understood: (request) -> the links as navi would read them back, or None when it's something else
SAID={
    "pause the video while you build": ["whenever a build starts, pause the video", "whenever a build is done or stops, play the video"],
    "Pause my tutorial while you're building.": ["whenever a build starts, pause the video", "whenever a build is done or stops, play the video"],
    "play the video while the build is running": ["whenever a build starts, play the video", "whenever a build is done or stops, pause the video"],
    "when the build is half done, resume the video": ["when the build is 50% done, play the video"],
    "when the build gets to 40% resume the video": ["when the build is 40% done, play the video"],
    "at 50% pause the video": ["when the build is 50% done, pause the video"],
    "every 25% play the video for 30 seconds": ["whenever a build gets another 25% done, play the video for 30 seconds"],
    "resume the video when the build is done": ["when the build is done, play the video"],
    "when you're done building play some jazz": ["when the build is done, play some jazz"],
    "When the watchtower build is finished turn on the kitchen light and say it's done":
        ["when the watchtower build is done, turn on the kitchen light and say it's done"],
    "let me know when the build is 75% done": ["when the build is 75% done, tell you"],
    "when I start Minecraft mode, turn the lights blue": ["whenever Minecraft mode starts, turn the lights blue"],
    "when I leave study mode resume the music": ["whenever Study mode ends, resume the music"],
    "whenever a timer goes off pause the video": ["whenever a timer goes off, pause the video"],
    "when I pause the video dim the lights": ["when the video pauses, dim the lights"],
    #not links
    "whenever the video is paused play the video": None, "when is my next test": None, "remind me at 5 to call mom": None,
    "remind me to stop building at 5": None, "play when doves cry": None, "set a timer for 10 minutes": None,
    "set the volume at 50%": None, "turn the lights on at 50%": None, "turn on the lights at half past 5": None,
    "tell me when you're done": None, "pause the music": None, "set a reminder every quarter": None,
}
for text, want in SAID.items():
    rules=modes.split_request(text)
    got=[modes.describe(r) for r in rules] if rules else None
    check(f"split {text!r}", got==want, got)
for text, want in {"pause the video": ("pause", 0), "Resume my tutorial, please": ("play", 0), "play the video for 30 seconds": ("play", 30),
                   "play the next video": None, "play the video for two more minutes": ("play", 120), "play video killed the radio star": None,
                   "pause the music": None, "play a video": None}.items():
    check(f"video {text!r}", modes.video_request(text)==want, modes.video_request(text))

#running links, with a pretend video
folder=tempfile.mkdtemp()
class World:
    def __init__(self):
        self.log=[]
    def video(self, action):
        self.log.append(action)
        return "ok"
def make(world, can=lambda text: True):
    return modes.Links(modes.Context(video=world.video, say=lambda t: world.log.append("say "+t), can=can,
                                     command=lambda t: world.log.append("run "+t), data_path=lambda n: os.path.join(folder, n)))
def ran(links, world):
    links.jobs.join()
    out, world.log=world.log, []
    return out
w=World()
links=make(w)
said=[]
builds=modes.Builds(links)
check("handled", links.handle("pause the video while you build", said.append) and len(links.rules)==2, said)
builds.start("hut"); check("start pauses", ran(links, w)==["pause"])
builds.progress("hut", 60); builds.start("hut"); check("a retry isn't a new start", ran(links, w)==[])
builds.finish("hut"); check("done plays", ran(links, w)==["play"])
builds.start("wall"); builds.close(); check("unfinished build plays too", ran(links, w)==["pause", "play"])
check("kept in the file", len(make(World()).rules)==2)
#several parts are one build
links.remove(0)
links.add(modes.make_rules("when the build starts", "say go"))
links.add(modes.make_rules("when the build is 50% done", "play the video"))
links.add(modes.make_rules("when the build is done", "say ready"))
links.add(modes.make_rules("the build is done", "say roof on", "roof"))
builds.plan("house", 2)
builds.start("house walls"); builds.progress("house walls", 80); check("40% of the whole", ran(links, w)==["say Go"], w.log)
builds.finish("house walls"); check("half of the whole", ran(links, w)==["play"])
builds.start("house roof"); builds.finish("house roof")
check("named part, then the whole", ran(links, w)==["say Roof on", "say Ready"])
check("one-time links are gone", links.rules==[], links.rules)
#every 25%, jumping over several at once is one step
links.add(modes.make_rules("every 25%", "play the video for 1 second"))
builds.start("a"); builds.progress("a", 10); builds.progress("a", 30); builds.progress("a", 40); builds.progress("a", 80)
check("every 25%", ran(links, w)==["play", "play"], w.log)
time.sleep(1.3); check("then pauses by itself, once", ran(links, w)==["pause"], w.log)
links.video("play", 1); links.video("play"); time.sleep(1.3)
check("a newer play cancels the pause", ran(links, w)==["play", "play"])
builds.close(); links.remove(0)
#modes, and links that aren't possible
links.add(modes.make_rules("when I start study mode", "pause the music"))
links.fire("mode_on", mode="agent"); links.fire("mode_on", mode="study"); links.fire("mode_on", mode="study")
check("only that mode, every time", ran(links, w)==["run pause the music"]*2)
picky=make(w, can=lambda text: False)
said.clear(); picky.handle("when the build is done turn off my pc", said.append)
check("refuses what links can't do", len(picky.rules)==1 and "can't do" in said[0], said)
for text in ("list my links", "what links do I have", "remove link 1"):
    said.clear(); check(text, links.handle(text, said.append) and "study mode" in said[0].lower(), said)
check("other requests pass through", not links.handle("what time is it", said.append) and not links.handle("open the links golf site", said.append))
with open(os.path.join(folder, modes.LINKS_FILE), "w") as f:
    json.dump([{"event": "build_progress", "steps": []}, {"event": "mode_on", "mode": "x", "steps": [{"do": "say", "text": "a"}]}, 5], f)
check("a damaged file is skipped", make(World()).rules==[])

#which video is paused and played, with pretend windows media controls (4 playing, 5 paused)
import types
import music
class Media:
    def __init__(self, app, status):
        self.source_app_user_model_id, self.status, self.calls=app, status, []
    def get_playback_info(self): return types.SimpleNamespace(playback_status=self.status)
    async def try_pause_async(self): self.status=5; self.calls.append("pause"); return True
    async def try_play_async(self): self.status=4; self.calls.append("play"); return True
def media(*sessions):
    class Manager:
        def get_sessions(self): return sessions
        def get_current_session(self): return sessions[0] if sessions else None
        @staticmethod
        async def request_async(): return Manager()
    music._session_api=lambda: Manager
    music._video_app=""
real_api=music._session_api
spotify, chrome, vlc, own=Media("Spotify.exe", 4), Media("Chrome", 4), Media("vlc.exe", 5), Media("Chromium.X", 4)
media(spotify, own, vlc, chrome)
check("pauses your browser, not spotify", music.video_control("pause")=="ok" and chrome.status==5 and spotify.status==4 and own.status==4)
own.status=5
check("pausing twice never starts it", music.video_control("pause")=="already" and chrome.calls==["pause"])
check("plays the one it paused", music.video_control("play")=="ok" and chrome.status==4 and vlc.status==5)
check("already playing", music.video_control("play")=="already" and music.video_state()=="playing")
media(spotify)
check("spotify isn't a video", music.video_control("pause")=="none" and music.video_control("play")=="none" and music.video_state() is None)
music._session_api=lambda: None
keys=[]
check("only the key without media controls", music.video_control("pause", lambda: keys.append(1))=="ok" and keys==[1] and music.video_control("pause")=="none")
music._session_api=real_api

#voice.py with a pretend game that places a block every 0.15 seconds
source=open("voice.py", encoding="utf-8").read()
v={"__name__": "voice_test", "__file__": os.path.abspath("voice.py")}
exec(compile(source[:source.index("#main code")], "voice.py", "exec"), v)
v["gui_queue"]=queue.Queue()
placed=set()
stop_at=[None]
class Game(socketserver.StreamRequestHandler):
    def handle(self):
        ask=json.loads(self.rfile.readline())
        if ask["action"]=="status":
            reply={"ok": True, "in_world": True, "world_name": "test", "dimension": "overworld"}
        elif ask["action"]=="check":
            right=sum(tuple(b) in placed for b in ask["blocks"])
            reply={"ok": True, "result": f"{right} of {len(ask['blocks'])} blocks match the plan"}
        elif ask["action"]=="build":
            for i, b in enumerate(ask["blocks"]):
                if i==stop_at[0]:
                    break
                placed.add(tuple(b))
                time.sleep(0.15)
            done=stop_at[0] is None
            reply={"ok": True, "result": f"Placed 9 blocks (plan has {len(ask['blocks'])})."+("" if done else " Ran out of time with 5 blocks left.")}
        else:
            reply={"ok": True, "result": "ok"}
        self.wfile.write((json.dumps(reply)+"\n").encode())
class Server(socketserver.ThreadingTCPServer):
    daemon_threads=True
server=Server(("127.0.0.1", 0), Game)
threading.Thread(target=server.serve_forever, daemon=True).start()
v["MC_PORT"]=server.server_address[1]
v["AI_FOLDER"]=folder
v["BuildFollower"].EVERY=0.1
w=World()
links=v["links"]
links.rules, links.ctx=[], modes.Context(video=lambda a: (w.log.append((a, len(placed))), "ok")[1], say=lambda t: w.log.append((t, len(placed))),
                                         command=v["link_command"], can=lambda t: bool(v["everyday_kind"](t)), data_path=lambda n: os.path.join(folder, n))
tool={f.__name__: f for f in v["MODE_TOOLS"]}
check("tools have descriptions", all(v["tool_schema"](f)["function"]["description"] for f in v["MODE_TOOLS"]+[v["mc_build_parts"], v["mc_watch_build"]]))
print(tool["link_modes"]("the build starts", "pause the video", "", False))
tool["link_modes"]("the build is 50% done", "play the video", "", False)
tool["link_modes"]("the build is done", "say finished", "", False)
layers="\n".join(["SSSSS_"]*4) #20 blocks and 4 of air that are right from the start
v["mc_build"]("hut", 0, 0, 0, "S=stone", layers, "")
v["end_request_builds"]()
out=ran(links, w)
check("live: start, half, done", [a for a, _ in out]==["pause", "play", "Finished"], out)
check("live: half is about half", len(out)==3 and 10<=out[1][1]<=16, out)
#a build that runs out of time, then is finished by running it again
placed.clear(); stop_at[0]=6
tool["link_modes"]("while you build", "pause the video", "", True)
v["mc_build"]("shed", 0, 0, 0, "S=stone", layers, "")
stop_at[0]=None
v["mc_build"]("shed", 0, 0, 0, "", "", "")
v["end_request_builds"]()
out=ran(links, w); check("live: retry is one build", [a for a, _ in out]==["pause", "play"], out)
#the user places the blocks
placed.clear(); links.remove(0)
tool["link_modes"]("the build is done", "play the video", "", False)
print(v["mc_watch_build"]("hut"))
v["end_request_builds"]() #the request ends, watching goes on
time.sleep(0.4); check("live: hand build isn't done yet", ran(links, w)==[])
for x in range(5):
    for z in range(4):
        placed.add((x, 0, z, "stone"))
time.sleep(0.6); out=ran(links, w)
check("live: hand build done", [a for a, _ in out]==["play"] and not v["hand_builds"], out)

#what links and other modes may run
for text, want in {"play some jazz": "music", "turn the lights blue": "smart home", "set a timer for 10 minutes": "reminder", "volume up": "volume",
                   "text mom hi": None, "read my latest email": None, "shut down my computer": None, "tell general on discord hi": None,
                   "read my clipboard": None, "open notepad": None, "goodbye": None, "minecraft": None}.items():
    check(f"everyday {text!r}", v["everyday_kind"](text)==want, v["everyday_kind"](text))
v["reminder_command"]=lambda text: v["hear"]()
try:
    v["link_command"]("cancel all reminders")
    check("a link never waits for an answer", False)
except ValueError:
    pass
check("listening works again after", v["_listen"].nobody is None)
#a video request goes to the video, not to music or the ai
links.ctx.video=lambda a: (w.log.append(a), "ok")[1]
v["handle_command"]("Pause the video"); check("spoken video request", ran(links, w)==["pause"])

print("all mode link checks passed" if not failed else f"{failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
