#lets navi's modes work together: "when this happens, do that" links between them, and how far a minecraft build is.
#  * things that happen (events) come from any mode: a build starts, reaches a percentage or finishes, a request in
#    minecraft is done, a timer goes off, a mode starts or ends, the video on this pc pauses or plays
#  * what a link does: pause or play the video, say something, or an everyday command (music, lights, volume, timers,
#    weather). Never anything private or anything that needs a yes, because nobody is there to answer when it runs
#voice.py calls fire() and the build tracker, and gives a Context, so this file can be tested on its own
import json
import os
import queue
import re
import threading
import time

LINKS_FILE="navi_links.json" #the links that stay, kept across restarts
MAX_LINKS=30
MAX_TEXT=200 #characters of what a link does
MODE_NAMES=("minecraft", "study", "agent", "ai")

class Context:
    #what links need from voice.py
    def __init__(self, video, say, command, data_path, post=lambda kind, value: None, video_state=lambda: None, can=lambda text: True):
        self.video=video #video("pause" / "play") -> "ok", "already" or "none" (nothing to control)
        self.say=say #says something without the microphone taking it for the user
        self.command=command #runs an everyday command; raises ValueError (with why) if it isn't one
        self.can=can #can(text): whether that's an everyday command, to say no when a link is made instead of when it runs
        self.data_path=data_path
        self.post=post #a line for the gui
        self.video_state=video_state #"playing", "paused" or None

#understanding "when ... do ..."
NUMBERS={w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
VIDEO=r"(?:the |my |this |that )?(?:(?:youtube|tutorial|build(?:ing)?) )?(?:video|tutorial|youtube|movie)"
BUILD=(r"(?:(?:the |my |your |this |a |navi'?s )?(?:minecraft )?(?:(?P<name>(?!(?:whole|entire|you|you're|i|i'm|navi|we|to|is|are) )[\w']+(?: [\w']+){0,3}?) )?"
       r"(?:whole |entire )?(?:minecraft )?(?:build|building|construction)|(?:i am|i'm|you are|you're|navi is|you|navi|i))")
PERCENT=(r"(?P<percent>\d{1,3} ?(?:%|percent)|half ?way|half|(?:a |one )?quarter|three quarters|(?:a |one )?third|two thirds)")
DONE=r"(?:done|finished|complete|completed|ready|over)"
EVENTS=[ #(event, how it's said). The first that fits wins
    ("build_every", rf"(?:every|each) {PERCENT}(?: (?:of )?{BUILD}| {DONE}| built)?"),
    ("build_progress", rf"{BUILD}(?:'s)?(?: is| gets| get| reaches| reach| hits| hit| are)?(?: to| at)? {PERCENT}(?: (?:{DONE}|built|through|mark|point|of the way|the way))*"),
    ("build_done", rf"{BUILD}(?:'s)?(?: is| gets| get| are)? (?:{DONE}|finish(?:es)?|ends|completes)(?: (?:building|the build|it|with (?:it|the build)))?"),
    ("build_start", rf"{BUILD}(?:'s)?(?: is| are)? (?:start(?:s|ed|ing)?|begin(?:s|ning)?)(?: (?:to build|building|the build|a build|it))?"),
    ("build_stopped", rf"{BUILD}(?:'s)?(?: is| gets| get| are)? (?:stop(?:s|ped)?|fail(?:s|ed)?|stuck|interrupted|pause[sd]?)(?: (?:building|the build|it))?"),
    ("milestone", rf"(?:the |a |each |every |the next |any )?milestone (?:is |gets )?(?:{DONE}|reached)|(?:you|navi) (?:finish(?:es)?|reach(?:es)?) (?:a|the|the next) milestone"),
    ("goal_done", rf"(?:the |my |your )?(?:minecraft )?goal (?:is |gets )?(?:{DONE}|reached)"),
    ("task_done", rf"(?:the |my |your |a )?(?:minecraft )?(?:task|job|request) (?:is |gets )?{DONE}|(?:you are|you're|navi is) {DONE} in minecraft"),
    ("timer_done", rf"(?:the |my |a |any )?(?:(?:focus|break|\w+ minute) )?timer (?:(?:is|gets) (?:{DONE}|up)|goes off|ends|finishes|runs out|rings)"),
    ("video_paused", rf"{VIDEO} (?:is |gets )?(?:pause[sd]?|stop(?:s|ped)?|ends|over)|i (?:pause|stop) {VIDEO}"),
    ("video_playing", rf"{VIDEO} (?:is )?(?:play(?:s|ing)?|start(?:s|ed)?|resume[sd]?)|i (?:play|start|resume|unpause) {VIDEO}"),
    ("mode_on", r"(?:i|we|you|navi) (?:start|enter|open|go into|turn on|goes into|starts|enters)s? (?P<mode>minecraft|study|agent|ai)(?: mode)?|(?P<mode2>minecraft|study|agent|ai) mode (?:is )?(?:on|start(?:s|ed)?|opens|turns on|begins)"),
    ("mode_off", rf"(?:i|we|you|navi) (?:leave|exit|end|close|stop|turn off|leaves|exits|ends)s? (?P<mode>minecraft|study|agent|ai)(?: mode)?|(?P<mode2>minecraft|study|agent|ai) mode (?:is )?(?:off|ends|stops|closes|turns off|{DONE})"),
]
WHENEVER=r"whenever|every time|each time|any time|anytime|always when"
WHEN=rf"{WHENEVER}|when|once|after|as soon as|if|at|on|while|as long as"
DO_VERB=r"(?:pause|resume|play|unpause|stop|turn|switch|set|say|tell|dim|make|start|let|remind|mute|unmute|continue|skip)"
EVENT_TEXT={"build_start": "{b} starts", "build_done": "{b} is done", "build_stopped": "{b} stops early",
            "build_end": "{b} is done or stops", "milestone": "a goal milestone is done", "goal_done": "the Minecraft goal is done",
            "task_done": "a Minecraft request is done", "timer_done": "a timer goes off", "video_paused": "the video pauses",
            "video_playing": "the video plays", "mode_on": "{m} mode starts", "mode_off": "{m} mode ends",
            "build_progress": "{b} is {p}% done", "build_every": "{b} gets another {p}% done"}
VOCABULARY=("the build starts, the build is 50% done, every 25%, the build is done, the build stops, a milestone is done, "
            "the goal is done, the task is done, the timer goes off, the video pauses, the video plays, I start Minecraft "
            "mode, I leave study mode")

def norm(text):
    t=str(text).lower().replace("\u2019", "'")
    t=re.sub(r"[,.!?;:]+(?=\s|$)", " ", t)
    t=re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(?:(?:hey |ok |okay )?navi |please |can you |could you )+", "", t) if not re.match(r"navi(?: is|'s)? ", t) else t

def percent_of(words):
    m=re.match(r"\d+", words)
    if m:
        return int(m.group(0))
    return next(n for w, n in (("three quarter", 75), ("two third", 66), ("half", 50), ("quarter", 25), ("third", 33)) if w in words)

def parse_event(text):
    #"the build is half done" -> {"event": "build_progress", "percent": 50}, or None
    t=norm(text)
    if re.fullmatch(PERCENT+rf"(?: {DONE})?", t):
        t="the build is "+t
    for event, pattern in EVENTS:
        m=re.fullmatch(pattern, t)
        if not m or (event in ("build_done", "build_start", "build_stopped") and not re.search(r"\bbuild|\bconstruction\b", t)):
            continue #"when you're done" on its own isn't about a build
        found=m.groupdict()
        rule={"event": event}
        if found.get("percent"):
            rule["percent"]=percent_of(found["percent"])
            if not 1<=rule["percent"]<=100:
                return None
        if found.get("name"):
            rule["build"]=found["name"]
        mode=found.get("mode") or found.get("mode2")
        if mode:
            rule["mode"]=mode
        return rule
    return None

def seconds_of(text):
    m=re.search(r"(?:for )?(?:the next )?(\d{1,4}|a|"+"|".join(NUMBERS)+r")(?: more)? (second|minute)s?$", text)
    if not m:
        return 0
    word=m.group(1)
    n=int(word) if word.isdigit() else NUMBERS.get(word, 1)
    return n*(60 if m.group(2)=="minute" else 1)

def video_request(text):
    #"pause the video" -> ("pause", 0), "play the video for 30 seconds" -> ("play", 30), else None
    m=re.fullmatch(rf"(pause|stop|play|resume|unpause|continue|start|keep playing) (?:playing )?{VIDEO}(?: again| please)*"
                   r"((?: for)? (?:the next )?(?:\d{1,4}|a|"+"|".join(NUMBERS)+r")(?: more)? (?:second|minute)s?)?(?: please)?", norm(text))
    if not m:
        return None
    action="pause" if m.group(1) in ("pause", "stop") else "play"
    return action, seconds_of(m.group(2) or "") if action=="play" else 0

def parse_do(text):
    #what a link does -> [{"do": "video", ...}, {"do": "say", ...}, {"do": "command", ...}], or None if it's empty
    steps=[]
    for part in re.split(rf"\s+and\s+(?:then\s+)?(?={DO_VERB}\b)|\s+then\s+", norm(text)):
        part=part.strip()
        if not part:
            continue
        video=video_request(part)
        say=re.fullmatch(r"(?:tell me|let me know|remind me|notify me|alert me|say)(?: that| to)?(?: (.+))?", part)
        if video:
            steps.append({"do": "video", "action": video[0], "seconds": video[1]})
        elif say:
            steps.append({"do": "say", "text": (say.group(1) or "")[:MAX_TEXT]})
        else:
            steps.append({"do": "command", "text": part[:MAX_TEXT]})
    return steps or None

def opposite(steps):
    #for "while": what undoes it when the build ends. Only the video can be undone
    if len(steps)==1 and steps[0]["do"]=="video" and not steps[0]["seconds"]:
        return [{"do": "video", "action": "pause" if steps[0]["action"]=="play" else "play", "seconds": 0}]
    return None

def make_rules(when, do, build="", always=None):
    #a link from its two halves. "while" makes two: one for the start, one for the end. Raises ValueError with why not
    w=norm(when)
    lead=re.match(rf"({WHEN}) ", w)
    word=lead.group(1) if lead else ""
    if lead:
        w=w[lead.end():]
    steps=parse_do(do)
    if not steps:
        raise ValueError("Say what to do when it happens.")
    named=re.sub(r"^(?:the|my) ", "", norm(build)) if build else ""
    if word in ("while", "as long as"):
        m=re.fullmatch(rf"{BUILD}(?:'s)?(?: is| are)?(?: (?:building|build|builds|running|going|going on|happening|in progress))*(?: (?:it|something|in minecraft))?", w)
        undo=opposite(steps)
        if not m or not undo or not re.search(r"\bbuild", w):
            raise ValueError("\"While\" works for pausing or playing the video while building.")
        extra={"build": named or m.group("name")} if named or m.group("name") else {}
        return [dict(event="build_start", steps=steps, keep=always is not False, **extra),
                dict(event="build_end", steps=undo, keep=always is not False, **extra)]
    rule=parse_event(w)
    if rule is None:
        raise ValueError("I don't know that moment. These work: "+VOCABULARY+".")
    if named and rule["event"].startswith("build_"):
        rule["build"]=named
    if rule["event"].startswith("video_") and any(s["do"]=="video" for s in steps):
        raise ValueError("A link can't control the video because of the video itself: it would fight you.")
    rule["steps"]=steps
    #"when" happens once; "whenever", "every 25%" and mode links stay until they're removed
    rule["keep"]=bool(always) if always is not None else bool(re.fullmatch(WHENEVER, word)) or rule["event"] in ("build_every", "mode_on", "mode_off")
    return [rule]

def split_request(text):
    #a spoken "when A, B" or "B when A" -> [rules], or None when it's something else
    t=norm(text)
    first=re.match(rf"(?:{WHEN}|every|each) ", t)
    if first:
        #the longest event at the front that fits, then what to do
        for cut in [m.start() for m in re.finditer(r" ", t)][::-1]:
            when, do=t[:cut], re.sub(r"^(?:then|please|also) ", "", t[cut+1:])
            if re.match(DO_VERB+r"\b", do):
                try:
                    return make_rules(when, do)
                except ValueError:
                    continue
        return None
    if not re.match(DO_VERB+r"\b", t):
        return None
    for m in re.finditer(rf" (?=(?:{WHEN}|every|each) )", t):
        try:
            when=t[m.end():]
            if re.fullmatch(rf"(?:(?:{WHEN}|every|each) )?{PERCENT}", when):
                continue #"set the volume at 50%" isn't about a build
            return make_rules(when, t[:m.start()])
        except ValueError:
            continue
    return None

def describe(rule):
    build=f"the {rule['build']} build" if rule.get("build") else "a build" if rule.get("keep") else "the build"
    when=EVENT_TEXT[rule["event"]].format(b=build, m={"ai": "AI"}.get(rule.get("mode"), str(rule.get("mode", "")).capitalize()), p=rule.get("percent"))
    done=[]
    for s in rule["steps"]:
        if s["do"]=="video":
            done.append(f"{s['action']} the video"+(f" for {s['seconds']} seconds" if s["seconds"] else ""))
        elif s["do"]=="say":
            done.append("say "+s["text"] if s["text"] else "tell you")
        else:
            done.append(s["text"])
    return f"{'whenever' if rule.get('keep') else 'when'} {when}, {' and '.join(done)}"

def good_rule(r):
    #a link read from the file is one navi could have written itself (a damaged or edited file is skipped, not trusted)
    if not isinstance(r, dict) or r.get("event") not in EVENT_TEXT or not isinstance(r.get("steps"), list) or not r["steps"]:
        return False
    if r["event"] in ("build_progress", "build_every") and not (isinstance(r.get("percent"), int) and 1<=r["percent"]<=100):
        return False
    if r["event"] in ("mode_on", "mode_off") and r.get("mode") not in MODE_NAMES:
        return False
    if not isinstance(r.get("build", ""), str):
        return False
    return all(isinstance(s, dict) and ((s.get("do")=="video" and s.get("action") in ("pause", "play") and isinstance(s.get("seconds"), int))
               or (s.get("do") in ("say", "command") and isinstance(s.get("text"), str))) for s in r["steps"])

def same_build(wanted, name):
    #"watchtower" fits a build called "Watchtower roof"
    words=lambda s: set(re.findall(r"[a-z0-9]+", str(s).lower()))-{"the", "a", "my"}
    return bool(words(wanted)) and words(wanted)<=words(name)

class Links:
    def __init__(self, ctx):
        self.ctx=ctx
        self.lock=threading.RLock()
        self.rules=[]
        self.jobs=queue.Queue() #what links do runs here one after another, so a build or a mode never waits for it
        self.worker=None
        self.video_lock=threading.Lock()
        self.video_turn=0 #goes up with every pause or play, so an old "for 30 seconds" can't pause a newer one
        self.video_quiet=0.0 #until then a change in the video is navi's own doing
        self.load()

    #keeping them
    def load(self):
        try:
            with open(self.ctx.data_path(LINKS_FILE), encoding="utf-8") as f:
                data=json.load(f)
        except (OSError, ValueError):
            return
        self.rules=[dict(r, keep=True) for r in data if good_rule(r)][:MAX_LINKS] if isinstance(data, list) else []

    def save(self):
        path=self.ctx.data_path(LINKS_FILE)
        try:
            with open(path+".tmp", "w", encoding="utf-8") as f:
                json.dump([r for r in self.rules if r["keep"]], f, indent=1)
            os.replace(path+".tmp", path)
        except OSError as e:
            print("links err;", e)

    def add(self, rules):
        for r in rules:
            for s in r["steps"]:
                if s["do"]=="command" and not self.ctx.can(s["text"]):
                    raise ValueError(f"A link can't do \"{s['text']}\". It can pause or play the video, say something, or control "
                                     "music, lights, volume and timers.")
        with self.lock:
            new=[r for r in rules if r not in self.rules]
            if len(self.rules)+len(new)>MAX_LINKS:
                raise ValueError(f"There are already {len(self.rules)} links. Remove some first.")
            self.rules+=new
            self.save()
        for r in new:
            self.ctx.post("system", "Link added: "+describe(r))
        return "Okay: "+", and ".join(describe(r) for r in rules)+"."

    def remove(self, number):
        #number counts from 1; 0 removes them all. Returns what to say
        with self.lock:
            if not self.rules:
                return "There are no links."
            if number==0:
                count=len(self.rules)
                self.rules=[]
                self.save()
                return f"Removed {'the link' if count==1 else f'all {count} links'}."
            if not 1<=number<=len(self.rules):
                return f"There are only {len(self.rules)} links."
            gone=self.rules.pop(number-1)
            self.save()
        return "Removed: "+describe(gone)+"."

    def text(self):
        with self.lock:
            if not self.rules:
                return "There are no links yet. Try: pause the video while you build."
            return " ".join(f"{i}: {describe(r)}." for i, r in enumerate(self.rules, 1))

    def wants(self, *events):
        with self.lock:
            return any(r["event"] in events for r in self.rules)

    #things happening
    def fire(self, event, name="", percent=0, before=0, part=False, mode=""):
        #part: one part of a bigger build, so only links that name it hear about it
        with self.lock:
            hits=[]
            for r in list(self.rules):
                kind=r["event"]
                if kind!=event and not (kind=="build_end" and event in ("build_done", "build_stopped")) \
                        and not (kind=="build_every" and event=="build_progress"):
                    continue
                if (r.get("build") and not same_build(r["build"], name)) or (part and not r.get("build")):
                    continue
                if r.get("mode") and r["mode"]!=mode:
                    continue
                if kind=="build_progress" and not before<r["percent"]<=percent:
                    continue
                if kind=="build_every" and int(before//r["percent"])>=int(percent//r["percent"]):
                    continue
                hits.append(r)
                if not r["keep"]:
                    self.rules.remove(r)
        for r in hits:
            self.ctx.post("system", "Link: "+describe(r))
            happened=EVENT_TEXT[event].format(b=f"the {name}" if name else "the build", m=mode.capitalize(), p=round(percent)).capitalize()
            for step in r["steps"]:
                self.jobs.put((step, happened))
        if hits:
            self.start_worker()
        return len(hits)

    def start_worker(self):
        with self.lock:
            if self.worker is None or not self.worker.is_alive():
                self.worker=threading.Thread(target=self.work, daemon=True)
                self.worker.start()

    def work(self):
        while True:
            step, happened=self.jobs.get()
            try:
                self.run_step(step, happened)
            except Exception as e:
                self.ctx.post("system", f"Link: that didn't work ({e}).")
            finally:
                self.jobs.task_done()

    def run_step(self, step, happened):
        if step["do"]=="video":
            if self.video(step["action"], step["seconds"])=="none":
                self.ctx.post("system", "Link: there's no video on this PC to control.")
        elif step["do"]=="say":
            self.ctx.say(step["text"].capitalize() or happened+".")
        else:
            self.ctx.command(step["text"])

    #the video
    def video(self, action, seconds=0):
        #pauses or plays it; play with seconds pauses it again after that long
        with self.video_lock:
            self.video_turn+=1
            turn=self.video_turn
            self.video_quiet=time.monotonic()+5
            result=self.ctx.video(action)
        if action=="play" and seconds and result!="none":
            timer=threading.Timer(min(seconds, 3600), self.video_time_up, (turn,))
            timer.daemon=True
            timer.start()
        return result

    def video_time_up(self, turn):
        with self.video_lock:
            if turn!=self.video_turn: #paused or played again since
                return
            self.video_turn+=1
            self.video_quiet=time.monotonic()+5
            self.ctx.video("pause")

    def watch_video(self, stop, every=2):
        #tells links when you pause or play the video yourself. Only looks while a link needs it
        last=None
        while not stop.wait(every):
            if not self.wants("video_paused", "video_playing"):
                last=None
                continue
            now=self.ctx.video_state()
            if last and now!=last and time.monotonic()>self.video_quiet:
                if now=="playing":
                    self.fire("video_playing")
                elif last=="playing":
                    self.fire("video_paused")
            last=now or ("paused" if last else None) #a closed video counts as stopped, once

    #spoken requests
    def handle(self, text, say):
        #True if this was about links or the video (and it's been dealt with)
        t=norm(text)
        video=video_request(t)
        if video:
            if self.video(*video)=="none":
                say("I can't find a video on this PC to "+video[0]+".")
            return True
        if re.fullmatch(r"(?:what|which|list|show|read)(?: me)?(?: are)?(?: all)?(?: my| the| your)?(?: active)?(?: mode)? links(?: do i have| are on| are active| are there)?", t):
            say(self.text())
            return True
        m=re.fullmatch(r"(?:remove|delete|clear|forget|cancel|turn off)(?: all)?(?: my| the| of my| of the)?(?: mode)? links?(?: number)?(?: (\d+|"+"|".join(NUMBERS)+r"))?", t)
        if m and (m.group(1) or re.search(r"\blinks$", t)):
            word=m.group(1) or "0"
            say(self.remove(int(word) if word.isdigit() else NUMBERS[word]))
            return True
        rules=split_request(t)
        if not rules:
            return False
        try:
            say(self.add(rules))
        except ValueError as e:
            say(str(e))
        return True

class Builds:
    #follows minecraft builds and tells the links. A build that ran out of time or got stuck stays open until close(), so
    #running it again to finish it isn't a second start. plan() joins several parts into one build with one percentage
    def __init__(self, links):
        self.links=links
        self.lock=threading.RLock()
        self.open={} #name -> percent so far
        self.whole=None #{"name", "parts", "done": {part: percent}, "percent", "started"}

    def plan(self, name, parts):
        with self.lock:
            self.close()
            self.whole={"name": name, "parts": parts, "done": {}, "percent": 0, "started": False}

    def start(self, name):
        with self.lock:
            whole=self.whole
            if whole and not whole["started"]:
                whole["started"]=True
                self.links.fire("build_start", whole["name"])
            if name not in self.open:
                self.open[name]=0
                self.links.fire("build_start", name, part=bool(whole))

    def progress(self, name, percent):
        with self.lock:
            before=self.open.get(name)
            if before is None or percent<=before:
                return
            self.open[name]=percent
            self.links.fire("build_progress", name, percent, before, part=bool(self.whole))
            self.whole_progress(name, percent)

    def whole_progress(self, name, percent):
        whole=self.whole
        if not whole:
            return
        whole["done"][name]=max(percent, whole["done"].get(name, 0))
        now=min(100, sum(sorted(whole["done"].values(), reverse=True)[:whole["parts"]])/whole["parts"])
        if now>whole["percent"]:
            before, whole["percent"]=whole["percent"], now
            self.links.fire("build_progress", whole["name"], now, before)

    def finish(self, name):
        #every block is right
        with self.lock:
            if name not in self.open:
                return
            self.progress(name, 100)
            del self.open[name]
            self.links.fire("build_done", name, 100, part=bool(self.whole))
            whole=self.whole
            if whole and sum(p>=100 for p in whole["done"].values())>=whole["parts"]:
                self.whole=None
                self.links.fire("build_done", whole["name"], 100)

    def drop(self, name):
        #it never really started (the game refused the plan) or won't go on
        with self.lock:
            if self.open.pop(name, None) is not None:
                self.links.fire("build_stopped", name, part=bool(self.whole))

    def close(self, keep=()):
        #the request is over: whatever isn't finished has stopped. keep: builds that go on without it
        with self.lock:
            for name in [n for n in self.open if n not in keep]:
                self.drop(name)
            whole, self.whole=self.whole, None
            if whole and whole["started"]:
                self.links.fire("build_stopped", whole["name"], whole["percent"])
