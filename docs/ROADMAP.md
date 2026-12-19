# Roadmap

Last updated: 2026-12-24. Earlier plans are in Git history.

## Goal

A fall monitor for a home with an elderly person. It runs on the family's own hardware, rarely raises a
false alert, and can answer what happened.

**Central question:** how far can false alerts be cut without missing falls, on a 6 GB laptop GPU?

**Rule for new work:** a feature goes in only if it helps that family and we can measure whether it did.

## Built

Video, webcam or RTSP in; falls and recoveries tracked; incidents stored with evidence; questions
answered from stored records; a local dashboard with live view, evidence and
review. Results and limits are in [BENCHMARKS.md](../BENCHMARKS.md).

## Next, in order

1. **Real evidence.** Try it on a webcam and record our own clips: lying down, sitting fast, bending, and
   getting up from the floor, which no clip we have shows
   ([RECORDING_PROTOCOL.md](RECORDING_PROTOCOL.md), [CONSENT_FORM.md](CONSENT_FORM.md)).
2. **Prove the new fall rule on unseen people.** Rule version 2 lost 5 of 61 falls instead of 10 on the clips
   it was designed on (BENCHMARKS.md section 6). It needs clips it has never seen: our own recordings or a
   second public set. Then look at falls the vision model wrongly rejects (2 of the 59 it was shown).
3. **One phone notification** with a keyframe, sent over the local network.
4. **Steady speed while the vision model loads.** Dashboard runs on two short clips took 21-38 ms per frame
   with the detector warm, but one run right after a cold start took 132 ms (p95 928 ms), over the 100 ms
   available at 10 fps. Measure it properly on a live camera, then consider keeping the model loaded.
5. **A 24-hour run** in a real room, to measure false alerts per day.

## Later, only if a measurement calls for it

Foveation and token pruning (D-008, D-013), semantic search, a runtime without PyTorch (D-014), separate
processes (D-015).

## Never

Face recognition or re-identification (D-003).

## Evaluation rules

- Subject 4 of GMDCSA24 has been used once. Any later result on it says so.
- Add a second public dataset or our own recordings before claiming an improvement.
- OmniFall labels are for evaluation only (D-016). Negative results are published.
