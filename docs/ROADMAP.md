# Roadmap

Last updated 2026-12-25. Earlier plans are in the Git history, and what became of them in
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

1. **Falls towards the camera.** In the [final test](../BENCHMARKS.md#ten-new-people-in-a-new-room) 9 of 10 forward falls were
   missed, because the outline stays taller than wide. Candidates: where the feet and the head are in the room instead of the
   shape of the outline, or a pose model with a permissive licence. The clips of that test then become development data, so the
   next test needs a third dataset.
2. **A real home for a week.** All clips so far are short and acted. Only days of ordinary life show how many false alarms a
   family would get. Needs a volunteer, not code.
3. **People getting up from the floor.** No public clip here shows it, so it is only tested with falls played backwards. The
   [recording protocol](RECORDING_PROTOCOL.md) and [consent form](CONSENT_FORM.md) are ready.
4. **A score that means something.** 0.7 is a cutoff, not a probability of 70%. With a few hundred reviewed incidents (the
   *Real fall* and *False alarm* buttons collect them) it can be calibrated.
5. **Is the vision model worth its memory?** It dismissed nothing on new people. Test it on many everyday moments, such as
   lying down on a bed, before keeping it as a filter.
6. **Somebody to call when Oculyx itself stops.** A second device that asks `/healthz` and raises the alarm.

## Only if a measurement calls for it

Several cameras, a runtime without PyTorch, a second process for the vision model, languages other than English.

## Never

Recognising who somebody is, sending video to a cloud, or calling it a medical device.

## Rules for measuring

- Subject 4 of GMDCSA24 has been used twice and CAUCAFall once. Neither counts as unseen any more.
- Nothing is tuned on the final test. If it is ever used to choose something, it becomes development data and says so.
- The labels of OmniFall are only for measuring ([D-010](DECISIONS.md#d-010-datasets-are-for-measuring-only)).
- Results that disappoint are published like the others.
