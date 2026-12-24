# What Oculyx stores

Oculyx sees people in their homes and records when they may have fallen. Treat its data like health data.
Everything stays in the `data` folder of the computer it runs on, unless you turn on phone alerts.

## Saved on the computer

| What | Where | Contents | Deleted |
|---|---|---|---|
| Incidents | `events/oculyx.db` | time, state, the vision model's score and sentence, your review | after 30 days |
| Pictures | `events/evidence/<id>.jpg` | one picture per incident | with the incident |
| Clips | `events/evidence/<id>.webm` | from 1.5 s before the fall to 0.5 s after it was noticed, 640 pixels wide, no sound | with the incident |
| Timeline | `events/oculyx.db` | when someone came into view, left, was upright or low; people are only numbers | after 30 days |
| Watched times | `events/oculyx.db` | when which camera was watched | after 30 days |
| Alerts | `events/oculyx.db` | text, time, whether it was delivered and answered | after 30 days |
| Log | `logs/oculyx.log` | technical messages; never a description, password or token | the oldest part, beyond 4 MB |
| Copy of the old store | `events/oculyx.db.v….bak` | everything above; written only by `oculyx db upgrade` | after 30 days |
| Settings | `oculyx.toml` | may hold access tokens and the camera's password: keep the file to yourself | by you |

"30 days" is `retention_days` in the [settings](USER_GUIDE.md#settings). It is checked when Oculyx starts and every
hour after that; nothing is deleted while Oculyx is not running. *Delete this incident* on the dashboard removes
one incident, its picture, clip and alerts at once.

Deleting does not overwrite the disk, and nothing is encrypted by Oculyx. Use disk encryption (BitLocker, LUKS)
if somebody else could get hold of the computer.

## Never saved

- **The live picture.** The last eight seconds are kept in memory only.
- **Sound.** Oculyx never opens a microphone.
- **Who somebody is.** There is no face recognition, and people are not recognised from one visit to the next.

One exception that you have to ask for: `oculyx run --annotate file.mp4` writes the whole video with boxes. It is
meant for finding faults, and Oculyx never deletes it.

## Leaves the computer

Nothing by default. There is no telemetry and no update check, and the dashboard loads nothing from the
internet. The model libraries are told to stay offline, and a missing or damaged model file is reported, not
downloaded. `python experiments/offline.py` runs Oculyx on a video and lists every attempt to reach another
computer: there is none. These things you can turn on or do yourself:

| When | What is sent | To whom |
|---|---|---|
| `[alerts] push` is set | the time and state of an incident, or a problem with the camera | the server you chose; ntfy.sh is run by a third party |
| `send_picture = true` as well | the incident's picture | the same server |
| `oculyx-bench fetch` | a normal download request | Hugging Face, Google or the dataset's host |

The vision model's sentence is never sent.

## In the browser

Whether sound and notifications are on, and, if an access token is set, a cookie that lasts until the browser is
closed. The cookie does not contain the token.
