"""Where a New video job is and how long is left (3.60). Pure: no Tk, no files.
A time is shown only when there is a measured one: MEASURED below, or what earlier videos on this PC took
(setting ai.timings, learn())."""
import time

LABELS = {'script': 'Writing the narration', 'facts': 'Checking the facts on the web', 'voice': 'Making the voice',
          'plan': 'Planning the shots', 'scene': 'Building the scene',
          'look': 'Second look: judging the frames', 'improve': 'Second look: improving the scene',
          'thumbs': 'Drawing the thumbnails', 'text': 'Writing the YouTube text and subtitles', 'short': 'Cutting the Short'}
OPTIONAL = ('facts', 'plan', 'improve', 'thumbs', 'text', 'short')   # steps a time estimate can do without until they start

# Seconds, Claude, 30-second narrated videos on the owner's PC (2026-12-27). 'scene' is between the two runs timed (404
# and 542 s); judging and improving were not timed apart, only their sum (about 400 s).
MEASURED = {'claude|30|voice|review': {'script': 40, 'voice': 15, 'scene': 470, 'look': 100, 'improve': 300},
            'claude|30|voice|plain': {'script': 25, 'voice': 15, 'scene': 400}}


def plan(voiced, review, text=False, short=False, shots=False, facts=False):
    """The steps of one job, in order (the keys ai_tasks.new_video reports with stage())."""
    return ((['script'] + (['facts'] if facts else []) + ['voice']) if voiced else []) + (['plan'] if shots else []) + ['scene'] + (['look', 'improve'] if review else []) + (['thumbs', 'text'] if text else []) + (['short'] if text and short else [])


def key(engine, seconds, voiced, review):
    return f"{engine}|{seconds}|{'voice' if voiced else 'music'}|{'review' if review else 'plain'}"


def expected(k, history):
    return {**MEASURED.get(k, {}), **((history or {}).get(k) or {})}


def learn(history, k, took):
    """history with what this job took: the mean of the old figure and the new one."""
    old = (history or {}).get(k) or {}
    new = {s: round((old[s] + t) / 2 if s in old else t) for s, t in took.items()}
    return {**(history or {}), k: {**old, **new}}


class Job:
    def __init__(self, steps, times=None, now=time.monotonic):
        self.steps, self.times, self.now = list(steps), dict(times or {}), now
        self.current = self.began = None
        self.heard = now()
        self.took = {}
        self.shown = 0.0

    def stage(self, step):
        if step not in self.steps or step == self.current: return
        self.close()
        self.current, self.began = step, self.now()
        self.heard = self.began

    def sign(self):
        """The AI said or did something."""
        self.heard = self.now()

    def close(self):
        if self.current: self.took[self.current] = self.now() - self.began
        self.current = None

    def state(self):
        """None before the first step. percent / left (seconds) are None when a step was never timed: no figure is shown
        and the window keeps a moving bar. 'improve' happens only when the reviewer asks for it, 'thumbs', 'text' and 'short' only for a channel,
        so a job never timed for them is timed without them until they start. The percentage never reaches 100 (the job ends it) and never goes back."""
        if not self.current: return None
        i = self.steps.index(self.current)
        t = self.now(); spent = t - self.began
        percent = left = fraction = None; over = False
        counted = [s for s in self.steps if s in self.times or s not in OPTIONAL or self.current == s]
        if all(s in self.times for s in counted):
            j = counted.index(self.current); usual = self.times[self.current]
            over = spent > usual * 1.25
            left = max(0, usual - spent) + sum(self.times[s] for s in counted[j + 1:])
            done = sum(self.times[s] for s in counted[:j]) + min(spent, 0.95 * usual)
            self.shown = max(self.shown, done / max(1, sum(self.times[s] for s in counted)))
            fraction = self.shown
            percent = min(99, int(fraction * 100))
        return dict(step=i + 1, of=len(self.steps), key=self.current, percent=percent, left=left, over=over,
                    fraction=fraction, quiet=t - self.heard)
