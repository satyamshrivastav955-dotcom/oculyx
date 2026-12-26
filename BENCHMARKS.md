# Benchmarks

What Oculyx can do and what it cannot, measured. Every table with numbers is written by `oculyx-bench report` from a record in
[`bench/records/`](bench/records) that names the version of the code, the hardware and the settings. CI fails if a table and
its record differ, or if a record is not shown here.

- [In short](#in-short)
- [How it is measured](#how-it-is-measured)
- [Falls](#falls)
- [From the fall to the message](#from-the-fall-to-the-message)
- [What the vision model should see](#what-the-vision-model-should-see)
- [Detector size](#detector-size)
- [Poor pictures](#poor-pictures)
- [Slow computers, lost pictures and getting up](#slow-computers-lost-pictures-and-getting-up)
- [Speed and memory](#speed-and-memory)
- [A full graphics card](#a-full-graphics-card)
- [A long run](#a-long-run)
- [Search by description](#search-by-description)
- [What these numbers do not show](#what-these-numbers-do-not-show)
- [Repeat it](#repeat-it)
- [Earlier versions](#earlier-versions)

## In short

- **The latest test on unseen people found 123 of 266 falls (46%)**, with a false alarm in 18 of 950 other clips (2%). Steep
  surveillance cameras, many slow falls, and clips that often end right after the fall.
  [More below](#the-third-test-new-people-under-surveillance-cameras).
- **The test before it found 29 of 50 (58%)**, and 38 of the same 50 after a repair. The repair did not make Oculyx reliable for
  new people and cameras.
- On the three people it was developed on Oculyx finds 59 of 61, on a fourth person of the same dataset 16 of 17.
- **The vision model earns its place, at a price.** In the latest test it silenced 73 of the rule's 91 false alarms, and 13 of 136
  real falls with them. In the two tests before, it had dismissed nothing.
- **Judging the posture of the body as well finds far more:** 156 instead of 110 of 230 falls, with a false alarm in 23 instead of
  18 of 721 other clips. It is a setting and not yet the default, because it missed one condition that was fixed beforehand.
  [More below](#the-posture-of-the-body-beside-the-outline).
- **A message is sent about four seconds after a fall begins.**
- **It keeps up with ten pictures a second** on a laptop, with 3.5 of 6 GB of graphics memory in use. While it checks a
  fall it manages nine.
- **In poor light it gets worse, and says so.**
- **Search by meaning finds a third to a half** of what belongs to a topic: useful for finding a moment again, not for proving
  that something never happened.

## How it is measured

**An event counts, not a picture.** An alarm is right if it comes between two seconds before a labelled fall and two seconds
after it; this was fixed before the first result. Each fall can be matched once, so a second alarm for the same fall is a
false one. An alarm is raised unless the vision model clearly says no, exactly as in the product.

The two seconds matter. The rule waits until the person has lain still for 0.8 s and the vision model needs about as long
again, so an alarm usually comes one to two seconds after the fall has ended. With one second instead of two, 29 of the 59
falls found on the development clips would count.

**People are split, not clips.** Clips of one person in one room are nearly copies of each other.

| Data | People | Clips | Used for |
|---|---|---|---|
| [GMDCSA24](https://doi.org/10.5281/zenodo.12921216), subjects 1 to 3 | 3 | 61 with a fall, 62 of everyday life | **development:** every choice was made on them, so results on them are optimistic |
| GMDCSA24, subject 4 | 1 | 17 with a fall, 20 of everyday life | **held out:** used once for the first version and once for the third; run again since, to see that nothing got worse |
| [CAUCAFall](https://doi.org/10.17632/7w7fccy7ky.4) | 10 | 50 with a fall, 50 of everyday life | **second test:** another dataset, room and camera; used once as a test, after everything was finished; since then subjects 1 to 5 for development and 6 to 10 as a check |
| [HARE](https://doi.org/10.5281/zenodo.24432867), its "val" and "test" clips by bright light | 14 named, some not | 266 with a fall, 950 without | **third test:** another dataset, room and cameras; used once |

The everyday clips show what is easily mistaken for a fall: lying down on a bed, sitting down, bending, picking something up.
When each fall begins and ends is taken from [OmniFall](https://huggingface.co/datasets/simplexsigil2/omnifall). One clip,
subject 2's third, is called a fall by GMDCSA24's authors and lying down by OmniFall; here it counts as everyday life.

**Uncertainty is shown.** With this few falls every rate comes with a 95% interval (Wilson). Differences smaller than the
interval mean nothing.

**The benchmark runs the product.** The same detector, tracker, rule, prompt and settings, in the same order.

**The commits named here** belong to the development history, which is not published. `main` is a condensed version of it, so they
cannot be looked up there.

**Hardware:** a laptop with an NVIDIA GeForce RTX 4050 (6 GB), an Intel Core i5-13450HX and 16 GB of memory, on Windows 11.

## Falls

<!-- compare:falls
**CAUCAFall**, unseen: the second test, before the repair | caucafall__shipped-v3
CAUCAFall now, no longer unseen | caucafall__shipped-v4
GMDCSA24, subject 4 | gmdcsa24-test__shipped-v4
GMDCSA24, subjects 1 to 3, used for development | gmdcsa24-dev__shipped-v4
-->
| | Falls found | False alerts | Recall [95% CI] | Precision [95% CI] | Median delay (s) | Code |
|---|---|---|---|---|---|---|
| **CAUCAFall**, unseen: the second test, before the repair | 29 of 50 | 7, 1 of them only "possible" | 0.58 [0.44-0.71] | 0.81 [0.65-0.90] | 3.67 | `39ea987` |
| CAUCAFall now, no longer unseen | 38 of 50 | 9, 1 of them only "possible" | 0.76 [0.63-0.86] | 0.81 [0.67-0.90] | 3.61 | `8b053ac` |
| GMDCSA24, subject 4 | 16 of 17 | 7, 4 of them only "possible" | 0.94 [0.73-0.99] | 0.70 [0.49-0.84] | 2.62 | `8b053ac` |
| GMDCSA24, subjects 1 to 3, used for development | 59 of 61 | 5, 4 of them only "possible" | 0.97 [0.89-0.99] | 0.92 [0.83-0.97] | 3.01 | `8b053ac` |
<!-- /compare:falls -->

The first row is the only one here about people whom nobody had looked at before. How the present version does with new people is
in the next section; it is scored differently and therefore not in this table.

### The third test: new people under surveillance cameras

**The rules, written before the test ran.** They and the program that scores were committed (`615c59c`) before Oculyx had seen any
of these clips, and nobody had watched one.

- **The clips.** [HARE](https://doi.org/10.5281/zenodo.24432867): volunteers in one room, filmed by four cameras in its corners.
  Used are the 1,216 clips that its authors put into their "val" and "test" parts, 266 of them with a fall. Their other clips
  were not downloaded and stay unseen.
- **What counts.** HARE says what a clip shows, not when. So a fall is found if there is an alarm while its clip plays or within
  two seconds after it. An alarm in any other clip is a false one. This is not the measure of the tests above, and the numbers
  cannot be compared one to one.
- **The result** is the whole product with its default settings. The version is the one that finds 38 of 50 in CAUCAFall.
  Nothing is changed for HARE, and the test runs once.
- **Short clips.** Some may end before somebody has lain still for the 0.8 s that the rule wants. The table therefore also has the
  rule alone with the last picture of every clip held for two seconds. That is an upper limit and not the result.
- **Uncertainty.** The same fall can be in up to four clips, and one person falls many times. The interval comes from drawing
  people, not clips.

**The result.**

<!-- generated:hare -->
Suite `hare`, system `fall-bbox-v3+rfdetr-nano-t0.15@10fps+confirm:qwen3vl-2b-nf4-f16-s640-fall-confirm-v1[0.3-0.7]`: 1216 clips, 172 minutes. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0e11bde`, 2026-12-26T07:57:46+00:00.

| The clip shows | Clips | With an alarm | Of these only "possible" | The rule alone | The rule alone, last picture held for 2 s |
|---|---|---|---|---|---|
| **A fall** | 266 | 123 | 24 | 136 | 182 |
| Getting down | 34 | 0 | 0 | 1 | 8 |
| Getting up | 239 | 4 | 2 | 7 | 24 |
| Sitting | 178 | 5 | 3 | 24 | 24 |
| Walking | 499 | 9 | 6 | 59 | 107 |

Falls found: 123 of 266, 0.46 [0.32-0.58]. With a second alarm in the same clip: 0.

| Person who falls | P10 | P11 | P12 | P14 | P15 | P17 | P24 | not named |
|---|---|---|---|---|---|---|---|---|
| Found | 20 of 30 | 5 of 9 | 8 of 10 | 12 of 29 | 12 of 24 | 33 of 52 | 9 of 44 | 24 of 68 |
<!-- /generated:hare -->

- **Fewer than half of the falls were found.** The repair after the second test was not enough for new people and cameras.
- **False alarms are rare:** 18 of 950 clips, 11 of them only "possible". That is thanks to the vision model. The rule alone would
  have raised an alarm in 91, most of them while somebody walks or sits. But the model also dismissed 13 of the 136 falls that
  the rule had noticed.

**Why 143 falls were missed.** Looked at after the result, with the detections of every clip and pictures of 18 of them:

| Falls | What happened |
|---|---|
| 84 | **The rule never saw a fall.** The person was found in nearly every picture; the shape of their outline did not say "fall" |
| 46 | **The clip ends too early** for the rule. With the last picture held for two seconds it reports them |
| 13 | **The vision model said no** |

- **The camera looks down steeply.** From there somebody who lies lengthwise or diagonally has an outline about as high as wide,
  and their head hardly moves down in the picture. An outline is too little information for this view.
- **Many falls are slow or acted in stages:** crouching, kneeling, then lying down. The rule asks for a fast drop. In 12 clips
  picked at random from the 84, 4 were of the first kind, 4 slow, in 3 the person ended on their knees or sat up at once, and one
  clip began in the middle of the fall.
- **How much is due to the short clips?** Of the 82 clips shorter than three seconds 21 were found, of the 184 longer ones 102 (55%).
  A real camera does not stop, so 46% is on the strict side. But 55% is not good either, and choosing the clips after the result
  would not be a test.
- **One mistake in the scoring was found afterwards.** Unnamed clips were not grouped by recording as the rules say, which made
  the interval slightly too narrow (0.33 to 0.57). It is corrected above, by scoring the saved
  answers of the one run again; no alarm changed.
- **These clips are no longer unseen.** The other 4,522 clips of HARE were not downloaded and can serve for a next test.

### The posture of the body beside the outline

An outline says little when the camera looks down steeply or a fall is slow. RF-DETR's pose model finds 17 points of each body
instead, and a small network (three times 44,000 parameters, in numpy) judges three seconds of their movement. It works *beside*
the present rule: either may report a possible fall, and only the vision model dismisses.

**The rules of the comparison** were committed (`b547d13`) before anything was built, and the finished version (`98a4ca9`) before the
check ran, once. The posture replaces the present way only if all four conditions hold on people on whom neither was designed:

| Condition | Present version | With the posture | |
|---|---|---|---|
| at least 97 of 188 falls in HARE | 78 | 116 | met |
| at least 32 of 42 falls in the other two | 32 | 40 | met |
| a false alarm in at most 27 of 721 everyday clips | 18 | 23 | met |
| ten pictures a second while the vision model works, within 6 GB | 9.0, 3.5 GB | 8.4, 3.4 GB | **missed**; the memory is fine |

<!-- generated:posture -->
Outline: `fall-bbox-v3+rfdetr-nano-t0.15@10fps+confirm:qwen3vl-2b-nf4-f16-s640-fall-confirm-v1[0.3-0.7]`.
Posture: `fall-bbox-v3+posture-v1+rfdetr-pose-t0.15@10fps+confirm:qwen3vl-2b-nf4-f16-s640-fall-confirm-v1[0.3-0.7]`.
NVIDIA GeForce RTX 4050 Laptop GPU, commit `98a4ca9`, 2026-12-26T10:13:21+00:00.

| People of the check | Falls | Found by the outline | Found with the posture | Other clips | False alarm, outline | False alarm, posture |
|---|---|---|---|---|---|---|
| HARE | 188 | 78 | 116 | 676 | 11 | 16 |
| CAUCAFall | 25 | 16 | 23 | 25 | 1 | 1 |
| GMDCSA24 | 17 | 16 | 17 | 20 | 6 | 6 |
| **All** | 230 | 110 | 156 | 721 | 18 | 23 |

Falls that only the second finds: 48. Falls that only the first finds: 2.
<!-- /generated:posture -->

- **It finds 156 instead of 110 of 230 falls**, and loses only 2 that the outline finds. In HARE that is 0.62 [0.39-0.80] instead of
  0.41 [0.24-0.57], with intervals from drawing people. All three named people who fall there gain: 12 to 18 of 24, 33 to 44
  of 52, and 9 to 16 of 44.
- **Five more false alarms in 721 clips:** 8 new ones, 5 of them somebody walking, and 3 old ones gone.
- **This is not a test on a new home.** The people are others than those of the design, but the rooms and cameras are the same, and
  the network may have learned them. In 68 falls of HARE the person is not named and may be one of the design. A next test needs
  other rooms.
- **What it still misses in HARE:** in 60 of 72 falls neither rule reports anything, and 12 are dismissed or noticed too late.
- **It needs the graphics card.** On the processor alone it manages 1.3 pictures a second, the present detector 7.6.

**The speed condition was missed, and the present version misses it as well** (9.0): it asked for more than the product has ever done. It
is measured under a check that never ends; in a home a check takes three seconds after a possible fall. So does it matter? Looked
at after the result, with the rules alone, on the design people and with networks that never saw them:

<!-- generated:posture-slow-dev -->
People of the design: 164 falls, 361 other clips. NVIDIA GeForce RTX 4050 Laptop GPU, commit `4f1b61b`, 2026-12-26T10:30:50+00:00.

| Pictures that arrive | Falls noticed, outline | Falls noticed, with posture | False reports, outline | False reports, with posture |
|---|---|---|---|---|
| 10 a second | 128 | 151 | 39 | 38 |
| 8 a second: 0.4 s without any in every 2 s, as during a check | 118 | 146 | 38 | 40 |
| 5 a second | 124 | 145 | 27 | 34 |
| 3.3 a second | 112 | 148 | 29 | 35 |
| 2 a second | 72 | 104 | 16 | 17 |
<!-- /generated:posture-slow-dev -->

With the gaps that a check causes, the posture finds more than the present version does without any. That is an argument for changing the
condition, but a condition that is changed after the result is no condition. **So the present version stays the default for now**, and
the posture is a setting: `detector.size = "pose"`.

<!-- generated:speed-pose -->
13th Gen Intel(R) Core(TM) i5-13450HX, NVIDIA GeForce RTX 4050 Laptop GPU, commit `98a4ca9`, 2026-12-26T10:22:51+00:00. Before the test, other programs used 9% of the processor and 6% of the graphics card.

| Situation | Pictures per second | Time per picture: mean, median, slowest 5% (ms) | Longest gap (s) | Processor cores kept busy | GPU load | GPU clock (MHz) | GPU power (W) |
|---|---|---|---|---|---|---|---|
| Recorded video, as fast as possible | 25.9 | 38, 37, 51 |  | 1.0 | 40% | 2715 | 42.7 |
| Camera, vision model idle | 10.0 | 58, 56, 73 | 0.13 | 0.6 | 35% | 1319 | 15.8 |
| The same with PyTorch's usual number of threads | 10.0 | 55, 54, 64 | 0.12 | 9.3 | 38% | 1008 | 11.1 |
| The same, if Windows were allowed to slow down a hidden program | 5.6 | 179, 180, 219 | 0.27 | 1.0 | 29% | 929 | 9.6 |
| Camera, vision model checking falls without a pause | 8.4 | 99, 75, 346 | 0.43 | 1.4 | 50% | 2668 | 47.2 |
| Camera, vision model loading (the product waits instead) | 3.6 | 268, 125, 772 | 1.78 |  |  |  |  |
| Camera, detector on the processor | 1.3 | 762, 772, 790 | 0.82 | 9.9 | 1% | 230 | 3.4 |

| Vision model | Verdict (s) | Description (s) |
|---|---|---|
| alone | 0.80 | 1.42 |
| while watching | 0.88 | 2.28 |

| | Loading (s) | System memory (MB) | Oculyx's peak GPU memory (MB) | All GPU memory in use (MB) |
|---|---|---|---|---|
| detector | 13.9 | 1965 | 344 | 1441 |
| detector and vision model | + 12.6 | 2384 | 2372 | 3487 of 6140 |
<!-- /generated:speed-pose -->

Things found on the way: in four of ten pictures the pose model reports somebody twice, with almost the same box, which confused who
is who. That was noticed on the design people and repaired before the check, which is why the version was frozen twice. And compiling the model makes it a quarter faster, but then it sees a different number of
people in 28 of 150 pictures, so that is not used.

### Ten new people in a new room

**The test.** It ran once, with the version before this one.

- **21 of 50 falls counted as missed.** In 16 clips there was no alarm at all; in the other 5 it came more than two seconds after
  the end of the fall, which counts as a miss *and* as a false alarm.
- **What decides is the direction.** The camera hangs near the ceiling. Somebody who falls towards it lies lengthwise in the
  picture, and their outline stays taller than wide, as if they were standing. The rule asked for "wider than high" and could not
  notice that. This was so in 12 of the 16 clips without an alarm; in the other 4 the person did not lie low and still for long
  enough after a fast drop.

| Kind of fall, 10 clips each | Test: found, too late, no alarm | Now: found, too late, no alarm |
|---|---|---|
| to the right | 8, 2, 0 | 8, 2, 0 |
| to the left | 7, 1, 2 | 8, 1, 1 |
| from sitting | 7, 1, 2 | 7, 1, 2 |
| backwards | 6, 1, 3 | 7, 1, 2 |
| **forwards** | **1, 0, 9** | **8, 1, 1** |

- **Everyday life hardly disturbed it:** one false alarm in 50 clips, somebody kneeling down. The other 6 of the test are the 5
  late ones and a second alarm for the same fall. But these clips contain nobody lying down on a bed, which is what fools it
  elsewhere.
- **The vision model only cost time here.** It confirmed 35 of 36 possible falls, the one with the kneeling person too, was
  unsure about one, and dismissed none. Three falls that the rule had noticed in time became too late through the check.
- **The development clips could not have shown this.** In none of their falls was the outline still taller than wide in the two
  seconds after the fall; here it was in 16 of 50. That is what a second dataset is for.

**The repair.** In the missed falls the *head ends up where the feet were*: it comes down by 0.83 to 1.09 body lengths in little
more than a second. In none of the 132 everyday clips does it come down by more than 0.67 before somebody is still, whether they kneel, pick
something up, sit down or walk towards the camera. So somebody now also counts as low, whatever their outline, if the head came
down by 0.75. Time in which the detector did not see them does not count.

| Falls found by the rule and the vision model | Before | Now |
|---|---|---|
| subjects 1 to 5, on which the repair was designed | 16 of 25 | 22 of 25 |
| subjects 6 to 10, first run after the design was committed | 13 of 25 | 16 of 25 |

- **The gain is half as large on the people who were not used.** That is the more honest half of the table, and not quite
  honest either: the outlines of their missed falls had been looked at to explain the test, and one mistake in the repair was
  found on them.
- **No new false alarm in any everyday clip** of either dataset. The two that the table adds belong to real falls: one more is
  late, and one more is reported twice. 44 of the 50 falls now raise an alarm, 34 did before, 6 of them more than two seconds
  after the end.
- **The outcome had the same weakness.** Somebody lying lengthwise would have been reported as "upright again" after a second.
  Now the head must have come up again, too.
- **The rest:** in five of the six clips without an alarm the person does not lie still soon enough after a fast drop, or slides
  down slowly. In the sixth the detector loses them for a moment during the fall.

### A fourth person of the same dataset

One person, one room, 17 falls. The first version was tested on the same person once and found 14, with 4 false alarms
([earlier versions](#earlier-versions)). The third version was the second and last test on them; the present one gives the same
result.

- Falls are found about as often as on the development clips. False alarms are not: 7 in 37 clips instead of 5 in 123. Six come
  from everyday clips, and one is a second alarm for a fall that was already found, which the product would add to the same
  incident.
- **The vision model dismissed none of the 7**, but did tell them apart: all 16 falls were "confirmed", 4 of the 7 false alarms
  only "possible".

### The rule alone, and the development clips

The fall rule alone, without the vision model:

<!-- compare:rule
CAUCAFall, unseen, before the repair | caucafall__rule-v3
CAUCAFall now | caucafall__rule-v4
GMDCSA24, subject 4 | gmdcsa24-test__rule-v4
GMDCSA24, subjects 1 to 3 | gmdcsa24-dev__rule-v4
-->
| | Falls found | False alerts | Recall [95% CI] | Precision [95% CI] | Median delay (s) | Code |
|---|---|---|---|---|---|---|
| CAUCAFall, unseen, before the repair | 32 of 50 | 4 | 0.64 [0.50-0.76] | 0.89 [0.75-0.96] | 2.87 | `39ea987` |
| CAUCAFall now | 42 of 50 | 5 | 0.84 [0.71-0.92] | 0.89 [0.77-0.95] | 2.76 | `8b053ac` |
| GMDCSA24, subject 4 | 16 of 17 | 7 | 0.94 [0.73-0.99] | 0.70 [0.49-0.84] | 1.81 | `8b053ac` |
| GMDCSA24, subjects 1 to 3 | 59 of 61 | 9 | 0.97 [0.89-0.99] | 0.87 [0.77-0.93] | 2.22 | `8b053ac` |
<!-- /compare:rule -->

What happened on the development clips, the only ones that were all looked at one by one:

- **All five false alarms are somebody lying down on a bed.** Four of them say only "possible fall".
- **The vision model dismissed four alarms of the rule**, all rightly: sitting down with a book, dusting a bed, a stretching
  exercise and lying down on the floor. It was unsure about six, and two of those were falls. This is why an unsure answer
  still raises an alarm.
- **Two falls were missed**, both by the rule. One video ends before the person has lain still for 0.8 s. In the other a
  person sitting on the floor topples backwards, which hardly changes their outline.
- **Nobody was wrongly said to be up again** in the 59 incidents.

### How the rule got from 53 to 59 falls

Every fall that the first version missed was followed picture by picture, and three mechanisms were added. They were designed
by looking at these same clips, so this table shows that the known failures are fixed, not how the rule does on new people.

| Added alone to the first version | Falls found of 61 | False alarms | Why the first version missed them |
|---|---|---|---|
| nothing | 53 | 8 | |
| a new track nearby inherits the history of a lost one | 55 | 8 | the tracker lost the person during the fall |
| the top edge coming down by 30% of the body length counts as a drop | 56 | 8 | already seated or leaning, so never upright |
| dropping, then unseen for 1 s inside the picture | 55 | 8 | the detector did not recognise a body on the floor |
| all three | 59 | 9 | |

The result does not hang on the exact values: 57 to 60 falls are found and 8 to 11 false alarms raised if the 30% is anything
from 15% to 50%, and nothing changes if the 1 s is 0.5 to 2 s.

## From the fall to the message

The delays in the tables above are what the benchmark counts: when the rule noticed the fall, plus the time of the check. In
the real program more happens in between. So every fifth development clip with a fall was played at its real speed through the
whole product, with a small web server on the same computer in place of the phone.

<!-- generated:alarm-delay-dev -->
Suite `gmdcsa24[!subject=4]`, 12 falls played at their real speed. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T14:51:19+00:00.

| Seconds after the labelled start of the fall | Median | Slowest |
|---|---|---|
| The rule noticed the fall | 2.3 | 3.1 |
| The vision model had checked it and the alarm was raised | 4.2 | 5.2 |
| The message had reached the receiver | 4.3 | 5.2 |

From the rule noticing a fall to the message: 1.9 s (median). Played without an alarm, so not counted: none.
<!-- /generated:alarm-delay-dev -->

- **Expect about four seconds**, not the three that the benchmark's own figure suggests. That figure was fixed as the
  definition of a match before the first result and stays as it is, so that all versions can be compared. By the time of the
  message, a fall's two seconds of tolerance are often over.
- **The first measurement gave 6.5 seconds**, with another selection of 15 clips; for the three falls that are in both, 7.0
  became 4.4. The clip was saved before the check, and encoding it takes 2 to 3 seconds. Now the check comes first ([D-028](docs/DECISIONS.md#d-028-alerts-are-an-outbox)).
- The way over the internet to a real phone is not included.

## What the vision model should see

A check costs time and memory for every visual token, and their number depends only on how many pictures are shown and how
large they are. So where should the tokens go: to more pictures, to larger ones, or to the person? The same moments, everything
the rule reports plus a moment from each clip in which it reports nothing, were shown in different ways:

- the **whole picture**, scaled so that its longer side has the given number of pixels,
- the **person only**: the region in which they were during the fall and the 1.5 seconds before it, a little enlarged,
- **both** ("foveated"): the whole room small, and the person sharp.

The AUC says how well the model's score separates falls from everyday moments: 1 is perfect, 0.5 is guessing. "Said yes to"
counts scores of 0.5 and more.

<!-- generated:verification-dev -->
Suite `gmdcsa24[!subject=4]`: the same 61 falls and 62 everyday moments for every row. Prompt `fall-confirm-v1`. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T15:03:43+00:00, torch 2.14.1+cu126, transformers 5.22.1, bitsandbytes 0.50.2.

| As filmed | Precision | Falls said yes to | Everyday moments said yes to | AUC [95% CI] | Visual tokens | Time (s) | GPU memory (MB) |
|---|---|---|---|---|---|---|---|
| 16 x whole picture, 640 px | nf4 | 60 of 61 | 4 of 62 | 0.997 [0.991-1.000] | 1760 | 0.88 | 2151 |
| 16 x whole picture, 448 px | nf4 | 59 of 61 | 7 of 62 | 0.995 [0.985-1.000] | 896 | 0.43 | 1875 |
| 8 x whole picture, 960 px | nf4 | 59 of 61 | 6 of 62 | 0.994 [0.984-1.000] | 2040 | 1.08 | 2066 |
| 16 x person only, 448 px | nf4 | 60 of 61 | 7 of 62 | 0.992 [0.980-0.999] | 1120 | 0.52 | 1970 |
| 8 x whole picture, 640 px | nf4 | 59 of 61 | 7 of 62 | 0.989 [0.974-0.998] | 880 | 0.48 | 1889 |
| 8 x person only, 448 px | nf4 | 59 of 61 | 8 of 62 | 0.987 [0.968-0.998] | 560 | 0.41 | 1828 |
| 8 x whole picture, 448 px | nf4 | 59 of 61 | 5 of 62 | 0.986 [0.967-0.998] | 448 | 0.38 | 1752 |
| 8 x whole picture 224 px + person 320 px | nf4 | 57 of 61 | 6 of 62 | 0.982 [0.962-0.996] | 392 | 0.45 | 1749 |
| 8 x whole picture 320 px + person 448 px | nf4 | 59 of 61 | 8 of 62 | 0.981 [0.960-0.995] | 800 | 0.53 | 1858 |
| 4 x whole picture, 640 px | nf4 | 54 of 61 | 3 of 62 | 0.980 [0.959-0.994] | 440 | 0.33 | 1763 |
| 8 x whole picture, 640 px | bf16 | 60 of 61 | 12 of 62 | 0.979 [0.956-0.995] | 880 | 0.45 | 4351 |
| 8 x whole picture, 320 px | nf4 | 58 of 61 | 8 of 62 | 0.973 [0.945-0.993] | 240 | 0.34 | 1801 |
| 8 x whole picture 320 px + person 448 px | bf16 | 60 of 61 | 11 of 62 | 0.970 [0.942-0.992] | 800 | 0.49 | 4320 |

| Imitated far camera (40% size) | Precision | Falls said yes to | Everyday moments said yes to | AUC [95% CI] | Visual tokens | Time (s) | GPU memory (MB) |
|---|---|---|---|---|---|---|---|
| 16 x person only, 448 px | nf4 | 60 of 61 | 5 of 62 | 0.990 [0.974-1.000] | 832 | 0.38 | 1946 |
| 8 x whole picture, 960 px | nf4 | 60 of 61 | 6 of 62 | 0.988 [0.973-0.998] | 2040 | 1.08 | 2066 |
| 16 x whole picture, 640 px | nf4 | 60 of 61 | 5 of 62 | 0.988 [0.971-0.998] | 1760 | 0.78 | 2150 |
| 8 x person only, 448 px | nf4 | 59 of 61 | 7 of 62 | 0.984 [0.958-1.000] | 416 | 0.35 | 1828 |
| 8 x whole picture, 640 px | nf4 | 60 of 61 | 8 of 62 | 0.976 [0.951-0.994] | 880 | 0.48 | 1889 |
| 8 x whole picture 320 px + person 448 px | nf4 | 56 of 61 | 7 of 62 | 0.973 [0.943-0.994] | 656 | 0.45 | 1850 |
| 16 x whole picture, 448 px | nf4 | 55 of 61 | 6 of 62 | 0.952 [0.911-0.983] | 896 | 0.43 | 1875 |
| 8 x whole picture, 448 px | nf4 | 52 of 61 | 7 of 62 | 0.928 [0.873-0.970] | 448 | 0.38 | 1752 |
<!-- /generated:verification-dev -->

- **More pictures beat larger ones.** A fall is a movement. Sixteen pictures at 640 pixels separate best and are what the
  product shows.
- **Foveation did not help.** With as many pictures and about as many tokens, the whole picture was as good or better, both
  times. In these rooms the person is large enough to be seen without it.
- **When the person is small, cropping pays.** With the person at 40% of their size, the crop equals the best whole picture
  with less than half the tokens.
- **4-bit weights cost nothing here.** NF4 needs less than half the memory of bf16, takes about as long, and judged no worse.
- Most intervals overlap. The order of the rows is a reason for a default, not a proof.

**The two limits.** Every fall that the rule found gets a score above 0.30, and so do 5 of its 9 false alarms: below that, an
alarm is dismissed. From 0.70 a fall counts as confirmed. Both were read off these very clips.

## Detector size

RF-DETR comes in three sizes with a permissive licence. Does a larger one find more falls?

<!-- generated:detector-size-dev -->
Suite `gmdcsa24[!subject=4]`, cutoff 0.15, NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T15:05:02+00:00.

| RF-DETR | Pictures with a person found | Falls found of 61 | False alerts | Time per picture (ms, median) | GPU memory, peak (MB) |
|---|---|---|---|---|---|
| nano | 98% | 59 | 9 | 16.9 | 282 |
| small | 98% | 58 | 9 | 20.2 | 440 |
| medium | 99% | 58 | 10 | 29.5 | 588 |
<!-- /generated:detector-size-dev -->

No. The larger ones see a person in hardly more pictures, and the rule finds one fall less with them, which is chance. Nano is the
fastest and needs the least memory, so it stays.

## Poor pictures

Rooms are dark at night and cheap cameras are noisy. The development clips were made worse in software before the detector and
the vision model saw them: less light with the noise that a sensor then adds, noise alone, a picture out of focus, and fewer
pixels.

<!-- generated:robustness-pictures-dev -->
Suite `gmdcsa24[!subject=4]`, 61 falls. NVIDIA GeForce RTX 4050 Laptop GPU, commit `8b053ac`, 2026-12-25T18:04:40+00:00.

| Picture | Brightness of 255 (median) | Oculyx says that it cannot see | Pictures with a clearly seen person | Rule: found, false | With the vision model: found, false | Unsure |
|---|---|---|---|---|---|---|
| as filmed | 120 | in 0% of the clips | 98% | 59, 9 | 59, 5 | 6 |
| half the light | 60 | in 0% of the clips | 97% | 56, 9 | 56, 7 | 6 |
| a quarter of the light | 30 | in 0% of the clips | 94% | 56, 12 | 56, 8 | 8 |
| an eighth of the light | 15 | in 100% of the clips | 82% | 52, 10 | 51, 7 | 4 |
| a sixteenth of the light | 7 | in 100% of the clips | 46% | 45, 7 | 41, 4 | 19 |
| strong noise | 120 | in 0% of the clips | 88% | 54, 13 | 54, 10 | 13 |
| out of focus | 120 | in 0% of the clips | 91% | 55, 12 | 54, 11 | 7 |
| 320 pixels wide | 120 | in 0% of the clips | 98% | 59, 9 | 59, 6 | 6 |
| 160 pixels wide | 120 | in 0% of the clips | 95% | 57, 14 | 57, 9 | 9 |
<!-- /generated:robustness-pictures-dev -->

- **Light matters most.** With half or a quarter of it, three fewer falls are found, at an eighth eight fewer, and at a
  sixteenth nearly a third is lost.
- **Oculyx says so before it gets that far.** From an eighth of the light on it reports, in every clip, that the picture is too
  dark. The limit was raised for this reason: with the first one, an eighth of the light went by without a warning.
- **320 pixels across are as good as the original.** At 160 pixels, out of focus or with strong noise, two to five fewer
  falls are found and the false alarms double, although the vision model removes some. **Of this, Oculyx says nothing.**
- Artificial darkness is not a real night. Infrared pictures, which most cameras deliver in the dark, occur in
  some clips of the [second test](#ten-new-people-in-a-new-room), but were not measured separately.

## Slow computers, lost pictures and getting up

The saved detections of the development clips were thinned out before the tracker and the rule saw them.

<!-- generated:robustness-timing-dev -->
Suite `gmdcsa24[!subject=4]`, the rule alone. NVIDIA GeForce RTX 4050 Laptop GPU, commit `8b053ac`, 2026-12-25T18:04:32+00:00.

| Pictures that arrive | Falls found of 61 | False alerts | Median delay (s) |
|---|---|---|---|
| 10 pictures per second (as shipped) | 59 | 9 | 2.22 |
| 5 pictures per second | 58 | 9 | 2.15 |
| 3.3 pictures per second | 57 | 7 | 2.27 |
| 2 pictures per second | 33 | 4 | 2.50 |
| 10% of pictures lost (average of 3 random draws) | 58.7 | 9 | 2.23 |
| 30% of pictures lost (average of 3 random draws) | 58 | 10 | 2.24 |
| 50% of pictures lost (average of 3 random draws) | 56.7 | 8 | 2.35 |
| 0.5 s outage in the middle of every fall | 58 | 9 | 2.39 |
| 1 s outage in the middle of every fall | 59 | 9 | 2.52 |

Getting up, imitated by playing each fall backwards after it: noticed in 51 of 60, typically 0.4 s after it happened. 9 counted as still down and 0 as lost from view.
<!-- /generated:robustness-timing-dev -->

- **Three pictures a second are enough, two are not.** That is why Oculyx reports a computer that manages fewer than three.
- **Lost pictures hardly matter, not even a gap of a second in the middle of the fall.** That used to cost nearly half of the
  falls (34 instead of 59 found). Since the rule no longer counts the time in which it sees nobody, it costs none.
- **Getting up** is not shown by any public clip here, so each fall was continued by two seconds on the floor and then the same
  video backwards. A film played backwards is not a person getting up: this shows that the mechanism works, not how well.

## Speed and memory

<!-- generated:speed -->
13th Gen Intel(R) Core(TM) i5-13450HX, NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T14:55:20+00:00. Before the test, other programs used 24% of the processor and 0% of the graphics card.

| Situation | Pictures per second | Time per picture: mean, median, slowest 5% (ms) | Longest gap (s) | Processor cores kept busy | GPU load | GPU clock (MHz) | GPU power (W) |
|---|---|---|---|---|---|---|---|
| Recorded video, as fast as possible | 55.7 | 18, 17, 28 |  | 1.0 | 40% | 2653 | 36.2 |
| Camera, vision model idle | 10.0 | 43, 44, 55 | 0.13 | 0.4 | 32% | 807 | 9.2 |
| The same with PyTorch's usual number of threads | 10.0 | 44, 44, 50 | 0.11 | 9.3 | 37% | 481 | 5.6 |
| The same, if Windows were allowed to slow down a hidden program | 8.8 | 114, 115, 133 | 0.16 | 1.0 | 36% | 472 | 6.5 |
| Camera, vision model checking falls without a pause | 9.0 | 60, 37, 198 | 0.35 | 1.1 | 49% | 2510 | 41 |
| Camera, vision model loading (the product waits instead) | 4.7 | 200, 103, 524 | 2.03 |  |  |  |  |
| Camera, detector on the processor | 7.6 | 131, 130, 148 | 0.15 | 10.0 | 0% | 218 | 2.9 |

| Vision model | Verdict (s) | Description (s) |
|---|---|---|
| alone | 0.81 | 1.13 |
| while watching | 0.90 | 2.12 |

| | Loading (s) | System memory (MB) | Oculyx's peak GPU memory (MB) | All GPU memory in use (MB) |
|---|---|---|---|---|
| detector | 72.1 | 1706 | 282 | 1373 |
| detector and vision model | + 13.6 | 2134 | 2464 | 3571 of 6140 |
<!-- /generated:speed -->

- **Watching needs less than half of the time there is.** A picture takes longer than at full speed because the graphics card
  lowers its clock when it has little to do. That is why it stays cool and quiet, and it costs nothing that matters.
- **A check hardly disturbs watching:** 9 pictures a second instead of 10, with no gap longer than 0.35 seconds.
- **Loading the vision model does**, with gaps of up to two seconds. The product therefore loads both models before it begins
  to watch.
- **Two settings make a large difference**, and Oculyx sets both itself. With PyTorch's usual threads, nine processor cores are
  busy with nothing but waiting. And Windows slows down programs without a visible window: a picture then takes about 2.5
  times as long ([D-029](docs/DECISIONS.md#d-029-full-speed-awake-and-no-busy-waiting)).
- **The first start is slow.** Loading the detector took 72 seconds in this run, and 28 to 31 seconds in three repetitions
  right after it. Nearly all of that is Python loading PyTorch, Transformers and RF-DETR, some 3,200 files that the virus
  scanner looks at one by one.
- **A processor alone is not dependable for a camera.** It managed 7.6 pictures a second here with all its cores and nothing
  else to do; earlier runs beside other programs stayed below 4.

## A full graphics card

What happens to a check when the card's memory runs out? "Taken" is what another program held.

<!-- generated:memory-full -->
NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T14:58:40+00:00.

| Situation | Time for a check (s) | Score | Verdict |
|---|---|---|---|
| card free | 0.79 | 0.99 | confirmed |
| card filled by another program (4823 MB) | 0.80 | 0.99 | confirmed |
| that program closed | 0.80 | 0.99 | confirmed |
| Oculyx at its own limit | 0.31 | n/a | unconfirmed: not enough GPU memory for the vision model |
| limit back to normal | 1.01 | 0.99 | confirmed |
<!-- /generated:memory-full -->

- **Another program that fills the card does not stop Oculyx**, once its models are loaded: they keep their memory.
- **If Oculyx reaches its own limit**, the check ends at once without a verdict, and the fall is alerted as possible. The next
  check works again. In an earlier run beside other programs a check on the full card took 3.3 seconds, still with the same
  score.

## A long run

The development clips were played one after another without a pause through the whole product, each possible fall checked,
described and saved.

<!-- generated:soak -->
60 minutes of video without a pause. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T15:21:00+00:00.

| Video (min) | Real time (min) | Possible falls | Memory (MB) | GPU memory (MB) | Open handles | Threads | Time per picture (ms, median) | Database (KB) |
|---|---|---|---|---|---|---|---|---|
| 0.0 | 0.4 | 0 | 1906 | 1829 | 569 | 90 | 54.9 | 4 |
| 5.0 | 1.9 | 13 | 2398 | 2052 | 600 | 100 | 17.9 | 4 |
| 10.0 | 3.3 | 26 | 2593 | 2127 | 594 | 98 | 17.3 | 4 |
| 15.0 | 4.8 | 38 | 2446 | 2050 | 594 | 98 | 17.1 | 92 |
| 20.0 | 6.4 | 56 | 2559 | 2044 | 596 | 99 | 17.6 | 92 |
| 25.0 | 7.7 | 65 | 2463 | 2044 | 596 | 97 | 17.2 | 92 |
| 30.0 | 9.4 | 79 | 2386 | 2051 | 595 | 97 | 17.8 | 132 |
| 35.0 | 10.9 | 92 | 2432 | 1837 | 596 | 99 | 17.5 | 132 |
| 40.0 | 12.3 | 104 | 2433 | 1837 | 596 | 98 | 17.2 | 164 |
| 45.0 | 14.0 | 123 | 2317 | 2044 | 596 | 97 | 18.3 | 164 |
| 50.0 | 15.4 | 134 | 2315 | 2047 | 595 | 97 | 17.2 | 164 |
| 55.0 | 17.0 | 148 | 2218 | 2045 | 596 | 98 | 17.9 | 196 |

161 possible falls in 35420 pictures: 121 confirmed, 18 rejected, 22 unconfirmed. Without a picture or clip: 0. Without a description: 0. Database check: ok. After deleting everything, 0 files were left.
<!-- /generated:soak -->

- **Nothing grows.** Memory, open handles and threads are the same after five minutes and after fifty-five.
- **Nothing is lost.** Every possible fall has its picture, clip, verdict and description.
- An hour of video took about 20 minutes, with a possible fall every 7 seconds of real time. That is far more work than any
  home gives it, but it is not a month of waiting.

## Search by description

The vision model described one moment of each clip, in answer to three differently worded requests. The dataset's authors
described the same clips in their own words, and their text decides which of 16 topics, such as sitting or a bed, a clip belongs
to. Each topic was searched in plain words and in other words, by word and by meaning.

<!-- generated:search-dev -->
Suite `gmdcsa24[!subject=4]`: 123 described moments, 16 topics, each asked for in plain words and paraphrased. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T15:15:24+00:00.

| Description | Search by | Question | Precision | Recall | F1 | Right among the first five | Time per question (s) |
|---|---|---|---|---|---|---|---|
| one sentence | words | plain | 0.58 | 0.23 | 0.30 | 39% | n/a |
| one sentence | words | paraphrased | 0.11 | 0.07 | 0.06 | 9% | n/a |
| one sentence | meaning | plain | 0.57 | 0.33 | 0.37 | 52% | 1.52 |
| one sentence | meaning | paraphrased | 0.38 | 0.27 | 0.26 | 30% | 1.59 |
| with objects | words | plain | 0.40 | 0.37 | 0.32 | 34% | n/a |
| with objects | words | paraphrased | 0.16 | 0.12 | 0.09 | 14% | n/a |
| with objects | meaning | plain | 0.58 | 0.49 | 0.42 | 42% | 2.60 |
| with objects | meaning | paraphrased | 0.47 | 0.29 | 0.28 | 29% | 2.67 |
| before and after | words | plain | 0.52 | 0.38 | 0.38 | 40% | n/a |
| before and after | words | paraphrased | 0.11 | 0.08 | 0.07 | 12% | n/a |
| before and after | meaning | plain | 0.48 | 0.49 | 0.40 | 40% | 2.36 |
| before and after | meaning | paraphrased | 0.51 | 0.34 | 0.31 | 32% | 2.43 |
| before and after | loosely | plain | 0.46 | 0.53 | 0.39 | 39% | 2.08 |
| before and after | loosely | paraphrased | 0.43 | 0.41 | 0.32 | 31% | 2.14 |

Descriptions found by *meaning* for a name, which none of them contains: "anna" 0, "peter" 0, "grandma" 0.

Descriptions found by *loosely* for a name, which none of them contains: "anna" 64, "peter" 3, "grandma" 23.
<!-- /generated:search-dev -->

- **Word search is as good as meaning for the very words, and nearly useless for others.** Meaning loses much less when a
  topic is paraphrased (F1 0.31 against 0.07).
- **Neither is good.** By meaning, half of what belongs to a topic is found if it is asked for plainly, and a third if
  not. The product therefore never answers "no": it says how many incidents did not fit, and lists them all if none did.
- **Asking what happened before and after** does not help finding, on average, but keeps the fall itself in the description.
  The product uses it for that reason.
- **"Loosely" is the first wording of the question.** It found a little more, and also said yes to names that no description
  contains: 64 of 123 for "anna". The stricter wording says yes to none.
- A question over 123 descriptions takes about 2.4 seconds, and in practice the time in the question leaves far fewer.

## What these numbers do not show

- **How many false alarms a family gets.** The clips are short and full of action. "False alerts per camera-day" in the tables
  is arithmetic on a few minutes of video, not a forecast.
- **How it does with older people.** Everybody in the clips is a healthy adult who falls on purpose.
- **How it does with several people**, pets, or people half hidden by furniture.
- **That a real recovery is noticed.** HARE shows people getting up, but in clips of their own, cut off from the fall before.
- **That it runs for months.** The long run is hours of video in a row, not days of waiting.
- **Other hardware.** Everything ran on one laptop.

## Repeat it

```bash
uv sync --group ml
uv run oculyx-bench fetch rfdetr/ Qwen/Qwen3-VL-2B-Instruct/ gmdcsa24/ simplexsigil2/omnifall/ --yes  # 6.5 GB, verified
uv run oculyx-bench prepare gmdcsa24                                                       # videos and labels become a suite

uv run oculyx-bench run --suite gmdcsa24 --suite-dir data/suites/gmdcsa24 --system shipped --where-not subject=4
uv run oculyx-bench run --suite gmdcsa24 --suite-dir data/suites/gmdcsa24 --system rule --where-not subject=4

uv run oculyx-bench fetch caucafall/ --yes                                                 # 135 MB, the second test
uv run oculyx-bench prepare caucafall
uv run oculyx-bench run --suite caucafall --suite-dir data/suites/caucafall --system shipped

uv run oculyx-bench fetch hare/ --yes                                                      # 2.8 GB, the third test
uv run oculyx-bench prepare hare
uv run python -m oculyx.bench.whole_clips --suite hare --suite-dir data/suites/hare --out bench/records/hare.json

uv run oculyx-bench fetch rfdetr/pose --yes                                                # the posture, 164 MB
uv run python experiments/posture.py see                                                   # 80 minutes
uv run python experiments/posture_model.py cv && uv run python experiments/posture_model.py fit    # trains
uv run python experiments/posture.py design && uv run python experiments/posture.py slow
uv run python experiments/posture.py check

uv run python experiments/verification.py          # what the vision model should see
uv run python experiments/detectors.py             # detector size
uv run python experiments/robustness.py pictures   # poor pictures
uv run python experiments/robustness.py timing     # slow computers, lost pictures and getting up
uv run python experiments/delay.py                 # from the fall to the message
uv run python experiments/speed.py                 # and with: --detector pose --out bench/records/speed-pose.json
uv run python experiments/memory_full.py
uv run python experiments/soak.py
uv run python experiments/search.py describe && uv run python experiments/search.py search
uv run python experiments/offline.py               # lists every attempt to reach another computer

uv run oculyx-bench report                         # writes the tables from the records
```

Detections and the model's answers are kept in `data/cache/`, so repeating an evaluation takes seconds. Their keys contain
everything that could change them. The timings of the vision model are kept with its answers.

## Earlier versions

Every version that was measured stays here, whether it was better or not.

<!-- compare:earlier
Rule 1 | gmdcsa24-dev__box
Rule 1 + vision model with 8 pictures, 16-bit weights | gmdcsa24-dev__box+vlm
the same with 4-bit weights | gmdcsa24-dev__box+vlm-nf4
Rule 1 with a detector cutoff of 0.15 instead of 0.4 | gmdcsa24-dev__box-t015
the same + vision model with 8 pictures, 4-bit weights | gmdcsa24-dev__shipped
Rule 2 | gmdcsa24-dev__box-v2
Rule 2 + vision model with 8 pictures, 4-bit weights | gmdcsa24-dev__shipped-v2
Subject 4: rule 1 | gmdcsa24-test__box
Rule 2 + vision model with 16 pictures, unsure answers raise an alarm | gmdcsa24-dev__shipped-v3
the same without the vision model | gmdcsa24-dev__rule-v3
Subject 4: rule 1 + vision model with 8 pictures, 16-bit weights | gmdcsa24-test__box+vlm
Subject 4: rule 2 + vision model with 16 pictures | gmdcsa24-test__shipped-v3
Subject 4: rule 2 | gmdcsa24-test__rule-v3
-->
| | Falls found | False alerts | Recall [95% CI] | Precision [95% CI] | Median delay (s) | Code |
|---|---|---|---|---|---|---|
| Rule 1 | 52 of 61 | 8 | 0.85 [0.74-0.92] | 0.87 [0.76-0.93] | 2.26 | `526eed6-dirty` |
| Rule 1 + vision model with 8 pictures, 16-bit weights | 51 of 61 | 4 | 0.84 [0.72-0.91] | 0.93 [0.83-0.97] | 2.91 | `526eed6-dirty` |
| the same with 4-bit weights | 51 of 61 | 2 | 0.84 [0.72-0.91] | 0.96 [0.87-0.99] | 2.83 | `5c9c9d3` |
| Rule 1 with a detector cutoff of 0.15 instead of 0.4 | 53 of 61 | 8 | 0.87 [0.76-0.93] | 0.87 [0.76-0.93] | 2.23 | `5c9c9d3` |
| the same + vision model with 8 pictures, 4-bit weights | 51 of 61 | 3 | 0.84 [0.72-0.91] | 0.94 [0.85-0.98] | 2.71 | `95e49f1` |
| Rule 2 | 59 of 61 | 9 | 0.97 [0.89-0.99] | 0.87 [0.77-0.93] | 2.22 | `b123bce` |
| Rule 2 + vision model with 8 pictures, 4-bit weights | 56 of 61 | 3 | 0.92 [0.82-0.96] | 0.95 [0.86-0.98] | 2.71 | `b123bce` |
| Subject 4: rule 1 | 14 of 17 | 5 | 0.82 [0.59-0.94] | 0.74 [0.51-0.88] | 1.86 | `526eed6-dirty` |
| Rule 2 + vision model with 16 pictures, unsure answers raise an alarm | 59 of 61 | 5, 4 of them only "possible" | 0.97 [0.89-0.99] | 0.92 [0.83-0.97] | 3.00 | `0b17861` |
| the same without the vision model | 59 of 61 | 9 | 0.97 [0.89-0.99] | 0.87 [0.77-0.93] | 2.22 | `0b17861` |
| Subject 4: rule 1 + vision model with 8 pictures, 16-bit weights | 14 of 17 | 4 | 0.82 [0.59-0.94] | 0.78 [0.55-0.91] | 2.39 | `526eed6-dirty` |
| Subject 4: rule 2 + vision model with 16 pictures | 16 of 17 | 7, 4 of them only "possible" | 0.94 [0.73-0.99] | 0.70 [0.49-0.84] | 2.61 | `0b17861` |
| Subject 4: rule 2 | 16 of 17 | 7 | 0.94 [0.73-0.99] | 0.70 [0.49-0.84] | 1.81 | `0b17861` |
<!-- /compare:earlier -->

With 8 pictures the vision model could only say yes or no. With rule 2 it silenced two real falls, and one alarm came too late.
That is why it is now shown 16 pictures, and why an unsure answer raises an alarm. Rule 3 is the present one.

The sections on detector size, delay, speed, memory, the long run and search were measured with rule 2. Rule 3 gives the same
result for every development clip; one alarm comes a tenth of a second earlier.

### What a visual token costs

The first experiment, before there was a product, with drawn pictures of different sizes. It decided that 4-bit weights and a
small, fixed number of tokens are the way to stay within 6 GB.

- **Cost grows faster than the number of tokens.** From about 1,800 to 3,500 tokens, the time nearly tripled and the memory grew
  by about 2 GB.
- **With 16-bit weights the card is full at about 1,800 tokens**, with nothing else on it. "OOM" means that the limit was hit.
- **Without a limit, Windows hides that the card is full.** 3,584 tokens then "used" 7,017 of 6,141 MB and took 44 s, because
  graphics memory was moved to main memory. This is why Oculyx sets a limit.

<details><summary>The table</summary>

<!-- generated:b0_token_budget -->
Qwen3-VL-2B-Instruct on NVIDIA GeForce RTX 4050 Laptop GPU (6140 MB), transformers 5.14.1, torch 2.12.1+cu126, bitsandbytes 0.50.0, allocator capped at 95% of VRAM, 2026-11-03. Weights resident: bf16 4059 MB, nf4 1505 MB.

| Precision | Frames x resolution | Visual tokens | Prefill (s) | Peak VRAM (MB) |
|---|---|---|---|---|
| bf16 | 4 x 448x252 | 224 | 0.18 | 4133 |
| bf16 | 16 x 448x252 | 896 | 0.62 | 4416 |
| bf16 | 32 x 448x252 | 1792 | 1.51 | 5018 |
| bf16 | 64 x 448x252 | | OOM | |
| bf16 | 4 x 640x360 | 440 | 0.26 | 4201 |
| bf16 | 16 x 640x360 | 1760 | 1.39 | 4942 |
| bf16 | 32 x 640x360 | | OOM | |
| bf16 | 4 x 1280x720 | 1760 | 1.52 | 4913 |
| bf16 | 16 x 1280x720 | | OOM | |
| nf4 | 4 x 448x252 | 224 | 0.34 | 1590 |
| nf4 | 16 x 448x252 | 896 | 0.69 | 1860 |
| nf4 | 32 x 448x252 | 1792 | 1.63 | 2466 |
| nf4 | 64 x 448x252 | 3584 | 4.47 | 4466 |
| nf4 | 4 x 640x360 | 440 | 0.29 | 1650 |
| nf4 | 16 x 640x360 | 1760 | 1.44 | 2391 |
| nf4 | 32 x 640x360 | 3520 | 4.14 | 4206 |
| nf4 | 64 x 640x360 | | OOM | |
| nf4 | 4 x 1280x720 | 1760 | 1.55 | 2359 |
| nf4 | 16 x 1280x720 | | OOM | |
<!-- /generated:b0_token_budget -->

</details>

### Does the benchmark itself work?

CI runs it on drawn clips against a toy of a few dozen lines that was written to pass them. That says nothing about real rooms,
only that matching, metrics and the comparison with a stored baseline work.

<!-- generated:synthetic__toy-bgsub -->
Suite `synthetic`, system `toy-bgsub`: 15 clips, 5.0 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, commit `0b17861`, 2026-12-25T15:42:33+00:00.

| Falls found | Falls missed | False alerts | Precision [95% CI] | Recall [95% CI] | F1 | False alerts per camera-day | Median delay (s) |
|---|---|---|---|---|---|---|---|
| 3 | 0 | 0 | 1.00 [0.44-1.00] | 1.00 [0.44-1.00] | 1.00 | 0 | 0.98 |
<!-- /generated:synthetic__toy-bgsub -->
