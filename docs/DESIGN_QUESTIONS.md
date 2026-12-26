# Questions about the design

Short answers to the questions people ask about Oculyx, each with its evidence. All numbers are from
[BENCHMARKS.md](../BENCHMARKS.md); how the parts fit together is in [ARCHITECTURE.md](ARCHITECTURE.md), and what was
considered and rejected in [DECISIONS.md](DECISIONS.md).

- [What is it, in one minute?](#what-is-it-in-one-minute)
- [Why RF-DETR?](#why-rf-detr)
- [Why two stages, a detector and a vision model?](#why-two-stages-a-detector-and-a-vision-model)
- [How is a fall recognised?](#how-is-a-fall-recognised)
- [How do the state machines work?](#how-do-the-state-machines-work)
- [Why foveation, and why was it dropped?](#why-foveation-and-why-was-it-dropped)
- [What does quantisation cost?](#what-does-quantisation-cost)
- [How does it fit into 6 GB?](#how-does-it-fit-into-6-gb)
- [How does it remember what happened?](#how-does-it-remember-what-happened)
- [How do search by meaning and time work together?](#how-do-search-by-meaning-and-time-work-together)
- [What happens when the model is not sure?](#what-happens-when-the-model-is-not-sure)
- [What happens when something fails?](#what-happens-when-something-fails)
- [How are false alarms measured?](#how-are-false-alarms-measured)
- [How do you know that it works for new people?](#how-do-you-know-that-it-works-for-new-people)
- [What does it do for privacy?](#what-does-it-do-for-privacy)
- [What was surprising?](#what-was-surprising)
- [What are its limits?](#what-are-its-limits)
- [What would it take to watch ten cameras?](#what-would-it-take-to-watch-ten-cameras)

## What is it, in one minute?

Oculyx watches one camera on a normal laptop and tells the family when somebody seems to have fallen. A small network finds
people in every picture, ten times a second. A simple rule notices when somebody's outline drops and stays low. Only then
does a vision-language model look at those few seconds and say how likely a fall is. Everything is stored before it is judged,
so a failure can delay an alarm but not make a fall disappear. Later you can ask "did anyone fall near the bed last night?"
and get an answer made of stored facts, with the clip. Nothing leaves the computer unless you ask for alerts on your phone.

## Why RF-DETR?

Three reasons, in this order. **Its licence:** Apache-2.0, while Ultralytics YOLO is AGPL-3.0, which would apply to the whole
project. **Its design:** a transformer that gives each person once, so there is no separate step to remove duplicate boxes
and no threshold for it that would need tuning. **It is fast enough:** a picture takes less than half of the time that is
available at ten pictures a second.

It is used behind a small interface (`Detector`), so another one can be put in its place in one file. It has not been compared
with YOLO on these clips; that YOLO's licence ruled it out made the comparison pointless.

## Why two stages, a detector and a vision model?

Because each is bad at what the other does well.

| | Rule on the detector's boxes | Vision model |
|---|---|---|
| Time | about 20 ms a picture at full speed | most of a second for one moment |
| Misses falls | 2 of 61 in development, 18 of 50 in the second test, 130 of 266 in the third | dismissed 13 of 136 in the third test |
| Tells a fall from lying down quickly | no, both look the same as a box | mostly |

The vision model cannot look at every picture, and does not need to: it is asked about a few seconds, a few times a day. The
rule is tuned to miss little. On the development clips the model then dismisses 4 of the rule's 9 false alarms and no real fall.
On the eleven people of the next two tests it dismissed nothing, and it looked like the first thing to leave out. **The third test,
with 950 clips without a fall, changed that:** the rule alone raised a false alarm in 91 of them, with the model it was 18. The price
is 13 real falls that it dismissed too.

## How is a fall recognised?

[`rules/fall.py`](../packages/oculyx-perceive/src/oculyx/perceive/rules/fall.py) keeps four seconds of boxes per person and
asks for three things in order:

1. **A drop.** Within 1.2 seconds the box loses 35% of its height, or it turns from upright to lying within 0.7 seconds, or
   its top edge comes down by 30% of the body's length. The last one is for people who start sitting or leaning.
2. **Low.** The box is wider than high, or the head has come down by 75% of the body's length. The second is for falls towards
   the camera: the box stays as tall as before, but the head is now where the feet were.
3. **Still.** It hardly moves for 0.8 seconds. That is why the rule notices a fall about two seconds after it begins. The
   check adds about two more, so the message arrives after about four.

Two additions came from tracing every missed fall picture by picture. A person whose track breaks in the middle of the fall
keeps their history when a new track starts nearby. And somebody who drops and is then not seen for a second counts as well,
because detectors are bad at people on the floor.

It is a rule and not a trained classifier because there is far too little data to train one honestly: 128 falls by fourteen people.
Each condition can also be explained, tested and corrected.

## How do the state machines work?

There are three small ones instead of one large one, because they answer different questions with different evidence:

- **Posture of a person:** unknown, upright, low. From the outline, and only after it has held for half a second or a second.
- **Outcome of an incident:** down, upright again, lost from view. "Upright again" needs 60% of the earlier height for a
  second, so sitting up on the floor does not count, and a head that has come up again. "Lost from view" is not good news
  and is never shown as such.
- **Verdict on an incident:** pending, confirmed, unconfirmed, rejected. From the vision model, and a human's answer outranks it.

A second trigger within five minutes belongs to the same incident, unless that was dismissed: somebody who lay down on a bed,
which was judged harmless, can still fall out of it.

One list with *standing, walking, sitting, possible fall, confirmed fall, recovering* was the original plan. It cannot say
"the person is up again, and we still do not know whether it was a fall", which happens all the time because the verdict takes
longer. It also promises states that an outline cannot know: sitting on a chair and standing look alike to it.

## Why foveation, and why was it dropped?

The idea: a vision model's time and memory grow with the number of visual tokens, so spend them where they matter. Show a
small picture of the whole room for context, and a sharp one of the person.

It was built and compared with the plain picture on 123 identical moments. With eight pictures and about as many tokens, the
plain picture separated falls from everyday moments as well or better (AUC 0.986 and 0.989 against 0.982 and 0.981). What
helped was **more pictures, not sharper ones**: sixteen plain pictures reached 0.997. A fall is a movement, and in these rooms
the person already fills a good part of the picture, so there was little to sharpen. With the person made as small as in a
large hall, a crop of the person did as well as the whole picture with less than half the tokens, and foveation still did not
win.

So the product shows sixteen whole pictures. The code for the other views remains, because the comparison should be repeatable.

## What does quantisation cost?

Less than half the memory and, here, no accuracy. The same eight pictures, with 4-bit (NF4) and with 16-bit weights:

| | NF4 | bf16 |
|---|---|---|
| GPU memory, peak | 1.9 GB | 4.4 GB |
| Time for a verdict | 0.48 s | 0.45 s |
| Everyday moments taken for a fall, of 62 | 7 | 12 |
| AUC | 0.989 | 0.979 |

NF4 is not faster: the weights are unpacked again for every calculation. And it is not *better* either: the difference is
within the uncertainty of 123 moments. What can be said is that it was not worse. Only the weights are quantised; the
calculation runs in 16 bits.

Two other optimisations from the first plan were left out because they speed up something nobody waits for. The verdict is the
probability of the first word, so it needs no text generation at all. Faster decoding or a compressed cache would only shorten
the description, which arrives after the alarm.

## How does it fit into 6 GB?

By deciding what may use the card, and when:

- The detector needs about 0.3 GB and stays loaded. The vision model in 4 bits, with sixteen pictures, peaks at about 2.5 GB
  together with it.
- The number of visual tokens is fixed: always sixteen pictures of at most 640 pixels. A longer fall does not need more
  memory.
- PyTorch may use at most 90% of the card. Without a limit, Windows moves graphics memory to main memory without an error, and
  a check that takes 1.5 seconds took 44. With the limit it fails at once, and the fall is alerted without a verdict.
- One call at a time: a lock keeps searching and checking from using the model at once, and a search lets go of it after
  every 32 descriptions.
- Both models are loaded before watching begins. Loading one next to a running camera leaves three to five pictures
  a second.

## How does it remember what happened?

In one SQLite file with four main tables ([schema](ARCHITECTURE.md#database)). A *session* is a period of watching with its
start time. *Observations* are the timeline: came into view, was low, was upright. *Incidents* are possible falls with outcome,
verdict, description and evidence. *Alerts* are what was said to whom.

Times are seconds since the start of the session, on the camera's own clock. Adding the session's start gives the time of day.
So "what happened before the fall?" is a query for the minute before it, and works the same for a camera and a recording.

SQLite because a home has a few incidents a day, one computer and one writer. What matters is that nothing is lost: an
incident, its verdict and its alert are separate small transactions, and after a crash the open ones are closed as
"interrupted" and "unconfirmed".

## How do search by meaning and time work together?

Time first. "Did anyone fall near the bed last night?" is split into "last night", which becomes 21:00 to 06:00 and an exact
filter in the database, and "bed". Only the incidents of that night are then compared with "bed", so the slow step sees few
rows, and a vague search can never return the wrong day.

For the comparison, the vision model that is already in memory reads each stored description and answers whether it fits. A
vector database was planned. It would have needed a second model for the embeddings, a second store to keep in step with the
first, and gains speed only with many thousands of entries. Here 123 descriptions take about 2.4 seconds.

Measured with 16 topics in 123 descriptions, meaning finds about half of what belongs to a topic, and a third when it is asked
for in other words. Word search is as good for the very words and nearly useless for others. Neither is good enough to answer "no",
so the answer always says how many incidents did not fit, and lists them all if none did.

## What happens when the model is not sure?

The alarm is raised. The model's answer is a number between 0 and 1: from 0.7 the fall is confirmed, below 0.3 dismissed, and
in between it is *unconfirmed* and still alerted, with a careful wording ("may have fallen"). The same holds if the model is
missing, fails, runs out of memory or takes longer than 15 seconds.

The two limits come from the development clips: at 0.3 every fall survives and four of nine false alarms go. On new
people every fall that the rule had found survived as well, but so did all false alarms. The number is not a calibrated
probability. A dismissed fall stays in the list, and you can ask for it.

## What happens when something fails?

A monitor that sees nothing looks exactly like a quiet room. So each of these is noticed, shown and alerted: no picture, a dark
or covered lens, too few pictures a second, a failing vision model, an empty battery, a full disk. The camera is tried again
for ever, and each incident stands in the database before anything else happens to it. The full table, with the test for each
case, is in [ARCHITECTURE.md](ARCHITECTURE.md#when-something-goes-wrong).

One case is open: if the computer or the program stops, nobody is told.

## How are false alarms measured?

By event, not by picture. An alarm counts as right if it comes within two seconds of a labelled fall, and each fall can be
matched once: a second alarm for the same fall is a false one. The suite contains 62 clips of what is easily mistaken for a
fall, such as lying down on a bed, sitting down and picking something up.

The usual figure, false alarms per day, can be calculated from this but would mean nothing: the clips are sixteen minutes of
people doing suspicious things without a pause. It takes a week in a real home, which is the first item on the
[roadmap](ROADMAP.md).

## How do you know that it works for new people?

The clips are split by person, never by clip, because clips of the same person in the same room are nearly copies of each other.
Three people were used for development, and everything was chosen on them: the rule's limits, the model's settings, the cutoffs.
So the numbers on them are optimistic, and the tables say so.

**It works clearly worse for them, and that is known because it was tested.** The fourth person was kept back: 16 of 17 falls,
but 7 false alarms in 37 clips. Then came a second dataset with ten other people, another room and another camera, once, after
everything was finished: 29 of 50 falls.

The misses have one main cause. The camera there hangs near the ceiling, and somebody who falls towards it lies lengthwise in
the picture, so the outline stays taller than wide. The rule cannot see that. The development clips could not have shown it:
none of their falls ends that way, but 16 of the 50 new ones do.

**What was done with it.** First the result was published as it was. Then the rule was repaired on five of the ten people, committed,
and only then run on the other five. It finds 22 instead of 16 of 25 falls on the first five, and 16 instead of 13 on the
others. The gain is half as large where the rule was not designed, which is what overfitting looks like, and why "38 of 50
now" always stands next to "29 of 50 when it was a test".

**The third test proved that caution right.** Other people, another room, four steep surveillance cameras, 1,216 clips. The rules were
committed first, then it ran once: 123 of 266 falls, 46%. Some of that is the material, because many clips end right after the fall.
But in 84 falls the rule never fired although the person was clearly seen. An outline does not tell enough from steeply above, and
many falls are slow. That is why the next step was the posture of the body and not one more exception in the rule.

**The posture finds far more:** 156 instead of 110 of 230 falls of people on whom neither way was designed, with 23 instead of 18
false alarms in 721 other clips. It still is not the default. Four conditions had been written down before it was built, and it missed
the one on speed, 8.4 instead of ten pictures a second during a check. The present version misses it too, and the gaps cost hardly a
fall, but whoever built something should not be the one who changes the conditions afterwards. The rooms and cameras were also not new.

With this few falls the uncertainty is large, so every rate comes with a 95% interval.

## What does it do for privacy?

It keeps little and sends nothing. The live picture is only in memory; what is stored is a picture, a clip of a few seconds
and a sentence for each possible fall, for 30 days. There is no face recognition, and people are numbers that end when they
leave the picture. The page is served on this computer only; opening it to the network needs a long token. A test script
watches every network call while Oculyx runs and finds none. Details: [PRIVACY.md](PRIVACY.md),
[THREAT_MODEL.md](THREAT_MODEL.md).

## What was surprising?

- **Most missed falls were lost by the tracker, not by the shape rule.** Adding a pose model had been the plan. Tracing the
  misses showed that the person had been lost in the middle of the fall, where a pose model would have had nothing to look at.
- **Loading a model made it miss a fall.** While the vision model loaded, the detector dropped to three pictures a second.
- **The alarm waited for a file.** Every part was fast enough on its own, but the clip was saved before the check, and that
  took longer than the check itself. Measuring the whole way from the fall to the message showed 6.5 seconds. Changing the
  order made it 4.2.
- **A person on the floor counted as "upright again".** Repairing falls towards the camera brought it to light: standing before
  the fall was still being counted. A wrong all-clear is worse than a missed fall, and no test had asked for it.
- **The first question took three times as long.** The graphics card was not warmed up, and in a home the first question may be
  the real fall. It showed as two falls that a better rule seemed to lose.
- **Windows hides that graphics memory is full.** The check did not fail, it took thirty times longer.
- **Nine processor cores were busy with waiting.** PyTorch's threads spin until the next picture comes. One line brought 9.3
  busy cores down to 0.4, with exactly the same detections. The question that led there was why the same measurement gave
  different speeds on different days; the other half of the answer was that Windows moves a program without a window to the
  slowest cores.
- **The model says yes to names.** Asked which descriptions fit "anna", it chose half of them, although none contains a name.
  One more sentence in the question brought that to zero.
- **A false alarm hid the fall after it.** Somebody who lay down on a bed had an open incident until they stood up again, and
  falling out of the bed counted as part of it. No clip shows that, so no measurement could find it; reading the code once
  more did.
- **What the model is asked to describe decides what can be found.** Asked what the person is doing, it left the fall out of
  one description in five. Asked what happened first and what next, out of almost none.

## What are its limits?

- **In the latest test on unseen people it found 46% of the falls**, in the one before 58%.
- It misses falls under cameras that look down steeply, slow falls, and falls after which somebody keeps moving.
- It misses falls out of view, in the dark, or too far away.
- The clips are short, acted by healthy adults, mostly with one person in the room. Older people fall differently.
- An outline cannot tell a fall from lying down quickly, and the vision model corrects that only in part.
- Getting up is only tested with falls played backwards.
- It has not run in a real home for days, nor with a real network camera.
- If the computer stops, nobody is told.
- It is not a medical device, and it cannot replace a pendant alarm or a person.

## What would it take to watch ten cameras?

*This is an estimate; nothing of it is built.* The detector could take two to five cameras at ten pictures a second on this
card, depending on the clock at which it runs. Beyond that, pictures of several cameras would go through it together, or
cameras without movement would be looked at less often. Tracker, rule and scene monitor are small and exist once per camera
already, as separate objects. The vision model is shared: it is busy for a few seconds per possible fall, so a queue is
enough, and the alarm after 15 seconds covers the case that it is not. Each session in the database names its source already.
What would really change is testing: ten cameras raise ten times as many false alarms.
