# Decisions

Why Oculyx is built the way it is. Each entry gives the decision, the evidence and what it costs. The numbers are in
[BENCHMARKS.md](../BENCHMARKS.md); where one was chosen on the same clips it is scored on, the entry says so.

| | Decision | |
|---|---|---|
| **Product** | [D-001](#d-001-permissive-licences-only) Permissive licences only | in force |
| | [D-003](#d-003-nobody-is-identified) Nobody is identified | in force |
| | [D-005](#d-005-the-network-is-opt-in) The network is opt-in | in force |
| | [D-020](#d-020-nothing-in-the-code-for-later) Nothing in the code "for later" | in force |
| **Seeing** | [D-002](#d-002-rf-detr-nano-finds-people) RF-DETR Nano finds people | in force |
| | [D-022](#d-022-repair-the-rule-before-adding-a-pose-model) Repair the rule before adding a pose model | in force; what it could not repair led to D-030 |
| | [D-030](#d-030-the-posture-beside-the-outline-as-a-setting) The posture beside the outline, as a setting | to be decided: the default or not |
| | [D-019](#d-019-three-separate-questions-about-an-incident) Three separate questions about an incident | in force |
| **Understanding** | [D-018](#d-018-a-vision-model-checks-but-doubt-raises-the-alarm) A vision model checks, but doubt raises the alarm | in force |
| | [D-023](#d-023-more-pictures-no-foveation) More pictures, no foveation | in force |
| | [D-024](#d-024-4-bit-weights-under-a-hard-memory-limit) 4-bit weights under a hard memory limit | in force |
| | [D-025](#d-025-both-models-are-loaded-before-watching-begins) Both models are loaded before watching begins | in force |
| **Remembering** | [D-026](#d-026-sqlite-is-the-only-shared-state) SQLite is the only shared state | in force |
| | [D-027](#d-027-time-first-then-meaning-and-no-model-writes-the-answer) Time first, then meaning, and no model writes the answer | in force |
| **Telling** | [D-028](#d-028-alerts-are-an-outbox) Alerts are an outbox | in force |
| | [D-021](#d-021-the-dashboard-is-served-by-the-api-and-polls-it) The dashboard is served by the API and polls it | in force |
| | [D-031](#d-031-the-page-answers-one-question-first) The page answers one question first | in force |
| | [D-032](#d-032-the-online-demo-is-a-recording) The online demo is a recording | in force |
| **Building** | [D-015](#d-015-one-process-several-threads) One process, several threads | in force |
| | [D-014](#d-014-pytorch-is-part-of-the-product) PyTorch is part of the product | in force |
| | [D-029](#d-029-full-speed-awake-and-no-busy-waiting) Full speed, awake, and no busy waiting | in force |
| **Measuring** | [D-006](#d-006-the-benchmark-came-first) The benchmark came first | in force |
| | [D-010](#d-010-omnifalls-labels-are-for-measuring-only) OmniFall's labels are for measuring only | in force |
| | [D-011](#d-011-every-download-is-pinned-and-checked) Every download is pinned and checked | in force |
| **Given up** | [What turned out differently](#what-turned-out-differently) | |

## Product

### D-001 Permissive licences only
The code is Apache-2.0, and so are both models. Ultralytics YOLO, the usual choice for finding people, is AGPL-3.0 with a
paid alternative; using it would put the whole project under the AGPL. It is therefore not used at all. RF-DETR's largest
sizes and several pose models were ruled out for the same reason. [LICENSES.md](../LICENSES.md) lists everything.

### D-003 Nobody is identified
No face recognition, no recognising somebody from one visit to the next. People are numbers for as long as they stay in
view. A monitor for a home does not need to know who fell, and what it does not know it cannot leak. The search was
changed for this reason: asked for "anna", the vision model first said yes to every second description, although none
contains a name (D-027).

### D-005 The network is opt-in
The API listens on `127.0.0.1`. Any other address is refused at start without an access token of 24 characters or more: a
camera without a password in a home network shows the home to every guest and every cheap device. The loopback address is
not trusted blindly either, because any website open in the same browser can send requests to it: the `Host` header is
checked (DNS rebinding) and every change needs a custom header (cross-site requests).

### D-020 Nothing in the code "for later"
Fire, smoke and intrusion, an MQTT bridge, an encryption switch that did nothing, interfaces without a second
implementation: all were removed. A setting that has no effect is worse than none, because somebody relies on it.

## Seeing

### D-002 RF-DETR Nano finds people
- **Licence:** Apache-2.0 up to the medium size (D-001).
- **Design:** a transformer that outputs each person once. There is no separate step that removes duplicate boxes and has
  to be tuned.
- **Measured here:** 18 ms per picture at full speed. While watching it takes about 43 ms, because the graphics card slows
  its clock down when it has time, which is still less than half of the 100 ms between two pictures. It finds a person in
  98% of the pictures of the development clips.
- **Not measured:** a comparison with YOLO on these clips. The published accuracy figures come from the vendor.

The larger sizes were compared as well: [detector size](../BENCHMARKS.md#detector-size).

The cutoff is low, 0.15. Weak boxes are not reported as people, but they keep a track alive while somebody falls and is
hard to recognise.

### D-022 Repair the rule before adding a pose model
The first rule missed 8 of 61 falls. Traced picture by picture, most were lost by a lack of memory and not by the shape of
the box: the tracker lost the person in the middle of the fall, there had been no upright view, or the detector did not
see somebody on the floor. Three small additions brought back 6 of the 8 at no cost in time. A pose model would not have
helped where the detector lost the person, and the licences of the training data of the common ones are disputed
([mmpose #3275](https://github.com/open-mmlab/mmpose/issues/3275)).

The [second test](../BENCHMARKS.md#ten-new-people-in-a-new-room) asked the same question again: somebody who falls towards the
camera keeps the outline of somebody standing. Again the boxes were enough, because the head ends up where the feet were.

*Evidence against:* the [third test](../BENCHMARKS.md#the-third-test-new-people-under-surveillance-cameras). Under steep cameras the
rule never fired in 84 of 266 falls, although the detector saw the person nearly all the time. This is no lack of memory, and no
further addition to the outline is planned. A pose model with a permissive licence was compared next (D-030).

*Cost:* the outline cannot tell a fall from lying down quickly. That is what the vision model is for.

### D-030 The posture beside the outline, as a setting
RF-DETR's pose model (Apache-2.0) finds 17 points of each body, and a small network judges three seconds of them. It works beside
the outline rule: either may report, and only the vision model dismisses. On people on whom neither was designed
[it finds 156 instead of 110 of 230 falls](../BENCHMARKS.md#the-posture-of-the-body-beside-the-outline), with 23 instead of 18 false
alarms in 721 clips.

- **Why not the default yet:** one of four conditions that were fixed beforehand is missed, 8.4 instead of ten pictures a second while the
  vision model works without a pause. The present version misses it too. Changing a condition after the result is a decision for a
  person, not for whoever built it.
- **Why both rules:** they miss different falls, and a second opinion that can only add costs few false alarms, because the vision model
  sees each one.
- **Two reports of one fall** are one incident. If the first is dismissed while the second is waiting, the second gets a check of its own.

*Cost:* twice the time per picture, no use without a graphics card, and a network that was trained on acted falls in three rooms.

### D-019 Three separate questions about an incident
Whether the person is still down, whether the vision model believes in a fall, and what a human says about it are
different questions with different evidence. One list of states could not say "down, and not confirmed yet".

- **Upright again** needs height as well as shape, 60% of the earlier height for a second, so that sitting up on the floor
  does not count, and the head must have come up since the fall, so that lying lengthwise in the picture does not. The
  outline cannot tell standing from sitting on a chair, hence the careful wording.
- **Lost from view** is an answer of its own. The detector often loses people on the floor; to call that "left the room"
  would be a false all-clear.
- **An incident is stored before anything checks it.** Whatever fails afterwards, it stays, as unconfirmed.

## Understanding

### D-018 A vision model checks, but doubt raises the alarm
Why two stages: the rule sees every picture, but cannot tell a fall from lying down. The vision model
can, but takes most of a second, so it looks only at moments the rule has found.

The model's answer is its own probability of the word "yes" as its first word. From 0.7 a fall is confirmed, below 0.3 it
is dismissed, in between it is unconfirmed and still alerted. If the model fails, is unsure, too slow or missing, that is
also "unconfirmed". **Only a clear no silences a fall.**

*Evidence, development clips:* at 0.3 no fall that was found is lost and 4 of 9 false alarms go. On the eleven people of the next
two tests it dismissed nothing. In the third test, with far more everyday clips, it silenced 73 of 91 false alarms, and 13 of 136
real falls. *Cost:* those falls, and about a second for each check. The score is not calibrated.

### D-023 More pictures, no foveation
The plan was foveation: a small picture of the room plus a sharp one of the person. Tested on 123 identical moments
against the plain picture, a crop, and different numbers and sizes of pictures:

- **More pictures helped most.** 16 pictures at 640 pixels gave the best separation of falls from everything else.
- **Foveation did not help.** With as many pictures and about as many visual tokens, the plain picture was as good or
  better, twice.
- **A crop** was as good as the whole picture when the person was far away, with less than half the tokens. That is the
  setting to try first if a large room is ever the use.

So the product shows 16 whole pictures. The other two views stay in the code for the comparison only.

### D-024 4-bit weights under a hard memory limit
NF4 takes less than half the graphics memory of 16-bit weights, judged the same moments no worse, and leaves room for the
detector. The allocator is limited, because Windows does not report that graphics memory is full: it moves data to main
memory, and a check that takes 1.5 s took 44 s. With the limit it fails at once, and the fall is alerted without a
verdict.

### D-025 Both models are loaded before watching begins
Loading the vision model next to a running camera leaves 3 to 5 pictures a second for the detector, with gaps of up to two
seconds, and a fall was missed that way. So watching starts later, but complete. For the same reason a computer that
checks fewer than 3 pictures a second says so: at 2 a second, only 32 instead of 59 of 61 falls were found.

*Cost:* about a minute at the start, most of it for loading the libraries. *Consequence:* a processor alone is for
recordings. With nothing else to do, this one managed 7.6 pictures a second, but it needs all its cores for that, and in
earlier runs beside other programs it stayed below 4.

## Remembering

### D-026 SQLite is the only shared state
A home produces a few incidents a day, and everything about them has to survive a crash together. One file, no server, a
transaction for each step, and other programs can read while Oculyx writes. Whoever finds something out writes it there,
everyone else reads it there. A store from an older version is refused with a message instead of being changed silently;
`oculyx db upgrade` makes a copy first.

### D-027 Time first, then meaning, and no model writes the answer
"Did anyone fall near the bed last night?" is a time, a kind of answer, and something to look for.

- **The time becomes a database filter**, because it is exact. It also leaves few descriptions to read.
- **What is left is compared by meaning**, by the vision model that is in memory anyway. No vector database: for some
  hundred short sentences, an index of vectors would bring a second model and a second store to keep in step, and saves
  nothing. Word search takes over while the model is not loaded.
- **The answer is made of rows.** A language model could word it more nicely, and could report a fall that never was.
- **An answer must not sound better than the facts.** It says how long nobody watched, how many incidents did not fit, and
  lists all of them if none did.

*Evidence:* [search by description](../BENCHMARKS.md#search-by-description). For a topic in other words, meaning beats word
search clearly; for the very words they are equal. The model is asked what happens "first" and "next" because the older
question left the fall out of one description in five; for the other topics it makes no difference.

## Telling

### D-028 Alerts are an outbox
Every alert is stored before it is sent, and sent from there, eight times if necessary. A crash can delay a message or
send it twice, but not lose it. Twice is the right side to err on.

- An alert waits for the vision model, but at most 15 seconds, and it waits for nothing else. At first the clip was saved
  before the check, and encoding it took 2 to 3 seconds. No single part was slow, so no test showed it; it took a
  [measurement of the whole way](../BENCHMARKS.md#from-the-fall-to-the-message) to see that an alarm came 6.5 seconds after
  the start of a fall. Now it is 4.2.
- It is repeated after one and five minutes while the person is down, until somebody says that they respond.
- It contains the time and the state, never the model's sentence, and a picture only if that was turned on.
- What keeps falls from being noticed is alerted as well: no picture, too dark, too slow, battery, disk. A monitor that
  sees nothing looks exactly like a quiet room.

### D-021 The dashboard is served by the API and polls it
One address, one login, no cross-origin rules to get wrong, and nothing loaded from the internet, which the content
security policy enforces. One or two people look at it, so asking every few seconds is enough, and it recovers by itself
when the connection was gone. Off loopback, the token is exchanged for a cookie that scripts cannot read. Clips are WebM,
because the OpenCV build cannot write H.264 and browsers do not play what it can.

### D-031 The page answers one question first
The first page showed nine boxes of the same size, as a control panel does. Somebody who worries about a parent asks one thing: is
everything all right? So the page now starts with one sentence that answers it, and an alarm covers the width of every page.
- **It never says "all is well".** It says "No falls noticed", for how long somebody watched, and "Not watching" in the same size.
- **Colour has a meaning:** yellow is watched, red is a fall, green is up again. Everything else is grey, and no colour stands
  alone: each comes with a word or a shape.
- **Atkinson Hyperlegible** is a typeface made for people who see badly, and it comes with the page, because nothing is loaded from
  the internet (D-021).

Given up: everything at one glance. Speed and memory are under *Settings*.

### D-032 The online demo is a recording
Oculyx needs a graphics card and a camera at home, so it cannot run on a public website, and a video of a stranger's living room
should not be sent to one. The demo is the same page with a recording of what the real program answered while it watched acted
clips. It includes a false alarm that the vision model believed. Only the times are changed, to now, and the page says so. A visitor's
answers stay in the browser. The demo's code is in a build of its own and not in the program.

## Building

### D-015 One process, several threads
Three processes were planned, so that a failing vision model could not take the camera down. On a laptop with 16 GB, two
more Python processes with PyTorch cost more than they protect: failures of the model are caught, its memory is limited,
and the camera never waits for it. Measured, checking falls without a pause leaves 9 instead of 10 pictures a second for watching.

*Cost:* a crash inside a native library ends everything. A service manager has to restart it, and nobody is told
meanwhile.

### D-014 PyTorch is part of the product
A smaller runtime (ONNX for the detector, llama.cpp for the vision model) was planned. But the product has to run what was
measured, and a second runtime would have to be measured again for every change. The price is a download of several GB and
about half a minute to load the libraries. ONNX Runtime also fell back to the processor without an error when a library was
missing, which is why `oculyx doctor` now loads the real libraries and asks them, instead of reading version numbers.

### D-029 Full speed, awake, and no busy waiting
A monitor runs all day beside other programs, with nobody looking. Three defaults are wrong for that, and none of them can be
seen in the code. They showed when the same measurement gave different speeds on different days.

- **PyTorch waits by spinning.** It starts a thread for every core, and they keep the core busy until the next picture comes.
  With the graphics card doing the work, waiting was all they did: 9.3 of 10 cores were busy while watching. With one thread
  it is 0.4, the detections are bit for bit the same, and the vision model takes as long as before.
- **Windows 11 puts programs without a visible window on the slowest cores.** A picture then takes about 2.5 times as long.
  Oculyx asks Windows not to, and so do the measurements.
- **An idle computer goes to sleep.** While a camera is watched, Oculyx prevents that. Closing the lid still does it.

*Cost:* watching needs more energy than Windows would like. A recorded video does not keep the computer awake.

## Measuring

### D-006 The benchmark came first
Before the first detector there were labelled events, a matching rule and a metric. An event counts, not a picture: one
alert per fall, within two seconds of it, and a second alert for the same fall is a false one. Every table is generated
from a record with commit, hardware and settings, and CI fails if they differ. The benchmark runs the product's own
detector, rule, prompt and settings. It uses the product's packages, never the other way round, and a check enforces that.

The people are split, not the clips: three for development, one held out. Rates come with 95% intervals, because the
numbers are small.

### D-010 OmniFall's labels are for measuring only
They may not be used commercially, so they only measure, are downloaded by whoever wants to repeat the measurement, and are not
in this repository. No video is. The posture network (D-030) is the only thing that is trained here, and only with what the authors of
the clips say themselves: a fall or none ([LICENSES.md](../LICENSES.md#the-posture-network)).

### D-011 Every download is pinned and checked
Models and datasets come from a list with fixed versions, sizes and checksums; hosts that are not on the list are refused,
also after a redirect. The product itself never downloads anything.

## What turned out differently

Kept because a wrong turn explains the design, too.

| Then | What happened |
|---|---|
| Token pruning was the central idea (D-008) | It saves time on long videos. A fall is two to five seconds, and reading 16 pictures takes less than a second (D-013). Not built |
| Foveation was the central idea after that | Measured, and it did not help (D-023) |
| Faster decoding (CUDA graphs) and a compressed cache (KIVI) | The verdict is the probability of the first word, so there is nothing to decode. Only the sentence would come sooner, and it comes after the alarm |
| MQTT and Home Assistant (D-004, D-009) | One phone notification was needed first. A webhook reaches Home Assistant |
| Pose instead of boxes (D-016) | The misses had other causes (D-022). Much later it helped, beside the boxes (D-030) |
| Three processes (D-015), ONNX and llama.cpp (D-014) | One process and PyTorch, see above |
| Hardware tiers and probing of runtimes (D-007) | One supported kind of computer. The doctor tries the real thing |
| ChromaDB for the search | Not needed for some hundred sentences (D-027) |
| The project's own recordings with volunteers | A second public dataset with ten other people instead, and it showed what the first had not. The [protocol](RECORDING_PROTOCOL.md) is ready |
