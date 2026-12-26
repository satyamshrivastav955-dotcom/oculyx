# Roadmap

Last updated 2026-12-26. Earlier plans are in the Git history, and what became of them in
[DECISIONS.md](DECISIONS.md#what-turned-out-differently).

## Goal

A fall monitor for a home with an elderly person. It runs on the family's own computer, rarely raises a false alarm, and can
say what happened.

**The question behind the measurements:** how far can false alarms be cut without missing falls, on a laptop with 6 GB of
graphics memory?

**Rule for new work:** a feature goes in only if it helps that family and somebody can measure whether it did.

## Done

One camera, end to end: find and follow people, notice possible falls, check them with a vision model, save the evidence,
alert a phone, answer questions, and say when something keeps falls from being noticed. Every part is measured on public
clips and described in [BENCHMARKS.md](../BENCHMARKS.md).

## Next, in order of what it would teach

1. **Decide about the posture of the body.** RF-DETR's pose model and a small network beside the present rule were
   [compared with it](../BENCHMARKS.md#the-posture-of-the-body-beside-the-outline) on people on whom neither was designed. **Decided
   before it was built:**
   - *Designed on* HARE's "val" part, CAUCAFall subjects 1 to 5 and GMDCSA24 subjects 1 to 3. *Checked on* other people: HARE's
     "test" part, CAUCAFall subjects 6 to 10 and GMDCSA24 subject 4. The check is not a new test, because some of its clips have
     been looked at.
   - *It replaces the rule only if*, as the whole product and on the people of the check, it finds at least 97 of 188 falls in HARE
     (now 78) and at least 32 of 42 in the other two (now 32), raises a false alarm in at most 27 of 721 everyday clips (now 18), and
     keeps up with ten pictures a second while the vision model works, within 6 GB.
   - If it does not, that is the result.

   **The result:** 116, 40 and 23, all better than asked, and 8.4 pictures a second, which misses the last condition. The present
   version manages 9.0 there. So the rule stays the default, and the posture is a setting. If it becomes the default, computers
   without a graphics card must keep the present detector.
2. **The test after that.** 4,522 clips of HARE were never downloaded, among them a session in a darkened room. They are kept for one
   run of the next version, best with the posture. Some of their people may also be in the clips that were used, so check that first.
3. **A real home for a week.** All clips so far are short and acted. Only days of ordinary life show how many false alarms a
   family would get. Needs a volunteer, not code.
4. **People getting up from the floor.** HARE shows it only in clips cut off from the fall, so it is only tested with falls played
   backwards. The
   [recording protocol](RECORDING_PROTOCOL.md) and [consent form](CONSENT_FORM.md) are ready.
5. **A score that means something.** 0.7 is a cutoff, not a probability of 70%. With a few hundred reviewed incidents (the
   *Real fall* and *False alarm* buttons collect them) it can be calibrated.
6. **Falls that the vision model dismisses.** It silences 73 of 91 false alarms, but also 13 of 136 falls. See whether a lower limit or
   another question keeps more of them.
7. **Somebody to call when Oculyx itself stops.** A second device that asks `/healthz` and raises the alarm.

## Only if a measurement calls for it

Several cameras, a runtime without PyTorch, a second process for the vision model, languages other than English.

## Never

Recognising who somebody is, sending video to a cloud, or calling it a medical device.

## Rules for measuring

- Subject 4 of GMDCSA24 has been a test twice, CAUCAFall and the 1,216 clips of HARE once. None counts as unseen any more.
- Nothing is tuned on a test. If it is ever used to choose something, it becomes development data and says so.
- The labels of OmniFall are only for measuring ([D-010](DECISIONS.md#d-010-omnifalls-labels-are-for-measuring-only)).
- Results that disappoint are published like the others.
