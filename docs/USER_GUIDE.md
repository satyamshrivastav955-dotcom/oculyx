# User guide

Oculyx watches one camera on your own computer and tells you when someone seems to have fallen.

**It misses many falls and raises some false alarms**: in its latest test on new people, filmed
steeply from above, it found 123 of 266 falls ([measurements](../BENCHMARKS.md)). Use it as an extra pair of eyes. It does not replace a pendant alarm, a carer
or a visit, and it is not a medical device.

## What you need

- Windows 11, where Oculyx is developed and tried out, or Linux, where only the automatic tests run. 16 GB of
  memory and about 15 GB of free disk space.
- An NVIDIA graphics card with 6 GB of memory. Without one, Oculyx can analyse recorded videos, but it is too
  slow to watch a live camera, and falls stay "unconfirmed" because the vision model cannot run.
- A webcam, or a network camera that offers an `rtsp://` address.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js](https://nodejs.org) 22 or newer.

## Install

```bash
git clone https://github.com/satyamshrivastav955-dotcom/oculyx && cd oculyx
uv sync --group ml                                                            # several GB; once
uv run oculyx-bench fetch rfdetr/nano Qwen/Qwen3-VL-2B-Instruct/ --yes        # 4.7 GB of models; once
cd apps/dashboard && npm ci && npm run build && cd ../..                      # once, and after updates
uv run oculyx doctor                                                          # says if anything is missing
```

On Windows, if `uv sync` fails with a path error, set `UV_CACHE_DIR` to a short path such as `C:\uvcache` first.

## Place the camera

- Show the whole room and, above all, **the floor**. Someone who falls behind a sofa or out of the picture is
  not seen.
- Mount it at about head height or higher, looking slightly down, so that a standing person fits in the picture
  from head to feet.
- Choose a side from which people **cross** the picture instead of walking towards the camera. A fall straight
  towards it is harder to recognise, because the person then lies lengthwise in the picture.
- Leave a light on. In a dark room the camera sees nobody; Oculyx warns when the picture is too dark.
- One person per camera works best. People who overlap are easily confused with each other.
- Tell everyone who can be seen that they are being watched ([legal notes](LEGAL.md)). Never point it at a
  bathroom, a changing area or a neighbour's property.

**Test it before you rely on it:** sit down, lie down on the bed or sofa, and pick something up from the floor.
Then look at what was reported.

## Watch

```bash
uv run oculyx serve
```

Open <http://127.0.0.1:8780>, choose what to watch and press *Start watching*:

| Choose | Fill in | In the settings file and on the command line |
|---|---|---|
| Webcam | its number: 0 is the first, 1 the second | `0` |
| Network camera | its RTSP address; the password is never shown or logged | `rtsp://user:password@192.168.1.20/stream` |
| Video file, played like a live camera | where the file is | `replay:C:\videos\kitchen.mp4` |
| Video file, as fast as possible | where the file is | `C:\videos\kitchen.mp4` |

The eye at the top left shows the state, also in the browser's tab: **closed** means that nobody is watching, **yellow** that
Oculyx watches, **red** that somebody fell and nobody has answered yet.

Loading the models takes about a minute, the first time after a restart longer; watching starts when they are
ready. If the camera is lost, Oculyx keeps trying to reach it and tells you.

Keep the computer plugged in. While it watches a camera it does not go to sleep by itself, but **closing the lid
or pressing the power button still sends it to sleep, and then nobody is watching.** You can change what the lid
does in the Windows power settings.

To start watching by itself, set `camera.source` (see [Settings](#settings)). Without the dashboard, use
`uv run oculyx run --source 0`.

## What the words mean

![The page after a fall: a red band with the alarm and two buttons, the live picture with the person marked as down, and the latest incidents](images/page.webp)

*Real output from an acted clip of [GMDCSA24](https://doi.org/10.5281/zenodo.12921216) (CC BY 4.0); the person was blurred
before Oculyx saw it.*

*I'm responding* stops the reminders. *See what happened* opens the incident: its clip, what came before and after, and how sure
the vision model was. Choose a line to see that moment in the clip.

![An incident: the clip, what happened, how sure the vision model was, and the buttons "Real fall" and "False alarm"](images/incident.webp)

| On the page | Meaning |
|---|---|
| **Possible fall** | The person's outline dropped and stayed low. The vision model was unsure or has not answered |
| **Likely fall** | The vision model also thinks it was a fall |
| **Dismissed** | The vision model thinks it was not a fall. Kept in the list, but no alert is raised |
| **Unconfirmed** | No clear verdict, for example because the vision model is off. You are still alerted |
| **Upright again** | They were up for at least a second: standing, or sitting on a chair or bed |
| **Lost from view** | They were down and then no longer visible. This is *not* an all-clear |
| **Falls may be missed** | Something is wrong: no picture, too dark, covered, too slow, low battery or a full disk |

Mark each incident as *Real fall* or *False alarm*. Your answer outranks the model everywhere. The sentence
that describes an incident is written by the model and can be wrong.

You can ask in plain English:

| Ask about | For example |
|---|---|
| a time | "Did anyone fall last night?", "on Monday after 9 pm", "two hours ago", "show the fall at 14:05" |
| one fall | "Did the person get back up?", "How long were they on the floor?", "What happened before the fall?" |
| a place or thing | "Did anyone fall near a chair this week?", "the fall while getting out of bed" |

The last kind compares your words with the sentence saved for each incident. While the vision model is loaded, that is
while Oculyx watches, other wordings are found too; otherwise only the very same words. It misses some, so the answer
says how many incidents did not fit. Answers come from saved records only, and tell you for how long nobody was
watching. Under *The last 24 hours* the same is drawn: yellow was watched, dark was not. Oculyx cannot tell people apart: a question about "mum" is answered for anyone it saw.

## Alerts on your phone

Alerts always appear on the page. Under *Settings* you can add a sound and a desktop notification. To get them
on a phone as well, use [ntfy](https://ntfy.sh), a free app for Android and iPhone:

1. Install the ntfy app.
2. Make a long random topic name. Anyone who knows the name can read your alerts, so do not choose a simple one:
   `uv run python -c "import secrets; print(secrets.token_urlsafe(24))"`
3. Subscribe to that topic in the app.
4. Put it in `oculyx.toml`, in the folder where you start Oculyx:

   ```toml
   [alerts]
   push = "ntfy"
   url = "https://ntfy.sh/YOUR-RANDOM-TOPIC"
   ```

5. Send yourself a test: `uv run oculyx alerts test`. Then check that your phone also shows it when silenced.

This sends the time and state of an incident ("Someone may have fallen at 14:05 and is still down") through
ntfy's server. A picture is sent only if you set `send_picture = true`; the model's description never is. For
full privacy, run your own ntfy server and use its address. `push = "webhook"` posts the same data as JSON to
any address, for example Home Assistant.

You are reminded after one and five minutes while the person is still down, until somebody presses *I am
responding* or reviews the incident.

## Settings

Oculyx reads `oculyx.toml` from the folder it is started in, or the file given with `--config`. Every setting
is optional. These are the defaults:

<!-- settings: a test compares this example with the code -->
```toml
[api]
host = "127.0.0.1"        # "0.0.0.0" lets other devices in; needs access_token
port = 8780
# access_token = "..."    # 24 random characters or more

[storage]
data_dir = "data"
# models_dir = "..."      # default: "models" inside data_dir
retention_days = 30       # older incidents are deleted, checked every hour

[camera]
# source = "0"            # watched as soon as `oculyx serve` starts
fps = 10.0                # pictures checked per second; falls are missed below 3
max_side = 640            # longest side of the checked picture, in pixels

[detector]
size = "nano"             # "pose" also judges how the body moves and finds more falls; see below
threshold = 0.15
device = "auto"           # "cuda" or "cpu"

[vision]
enabled = true            # false: no vision model, every fall stays unconfirmed
precision = "nf4"         # "bf16" needs twice the graphics memory
frames = 16               # pictures shown to the vision model per check
describe = true           # write a sentence about each incident
confirm_from = 0.7        # the model's score from which a fall counts as confirmed
reject_below = 0.3        # and below which it is dismissed without an alert

[alerts]
push = "off"              # "ntfy" or "webhook"
# url = "https://..."
# token = "..."           # if the push server needs one
send_picture = false      # true lets a picture of your home leave this computer
# dashboard_url = "..."   # adds a link to the incident
wait_for_verdict_s = 15.0 # alert after this long even if the vision model has not answered
remind_after_s = [60.0, 300.0]
```

Any setting can also come from the environment: `OCULYX_ALERTS_TOKEN` is `token` in `[alerts]`.

Lowering `reject_below` lets more false alarms through and dismisses fewer real falls; 0 dismisses none.

`size = "pose"` [finds clearly more falls](../BENCHMARKS.md#the-posture-of-the-body-beside-the-outline) with a few more false alarms.
It needs an NVIDIA graphics card and one more download of 164 MB, after which `uv run oculyx doctor` says if everything is there:

```bash
uv run oculyx-bench fetch rfdetr/pose --yes
```

## Open the dashboard from another device

By default only this computer can open it. To allow others on your home network:

```toml
[api]
host = "0.0.0.0"
access_token = "PASTE-A-RANDOM-TOKEN"   # uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

The connection is **not encrypted**, so do this only on a network you trust, and never forward the port on your
router. From outside, use a VPN such as WireGuard or Tailscale, or a reverse proxy with HTTPS.

## Docker

```bash
echo "OCULYX_API_ACCESS_TOKEN=$(openssl rand -hex 24)" > .env
echo "OCULYX_CAMERA_SOURCE=rtsp://192.168.1.20/stream" >> .env
mkdir -p data
docker compose --profile gpu run --rm oculyx-gpu oculyx-bench fetch rfdetr/nano Qwen/Qwen3-VL-2B-Instruct/ --data /data --yes
docker compose --profile gpu up oculyx-gpu
```

This needs an NVIDIA card and the
[container toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
`docker compose up` builds a smaller image without either: enough to try the dashboard or analyse recorded
videos, too slow for a live camera. The smaller image is built and started by CI; the GPU image is **not tested**
there. Webcams are hard to pass into a container, on Windows especially: use a network camera, or run Oculyx
without Docker.

## Your data

Everything stays in the `data` folder on this computer. [PRIVACY.md](PRIVACY.md) lists what is saved and for how
long. *Delete this incident* removes its picture, clip and alerts for good. To remove everything, stop Oculyx and
delete `data/events` and `data/logs`. Nothing is encrypted: use disk encryption (BitLocker, LUKS) if others can
reach the computer.

After an update, Oculyx may ask you to run `uv run oculyx db upgrade`. It makes a backup first.

## Problems

| What you see | What to do |
|---|---|
| anything at all | run `uv run oculyx doctor`; details are in `data/logs/` |
| "did not respond" | check the camera's address in another player such as VLC; close programs that use the webcam |
| "Only … pictures a second are checked" | close other programs; plug in the laptop; keep `detector.size = "nano"` |
| "The picture is too dark" | leave a light on |
| the vision model "could not be loaded" | another program uses the graphics card's memory: close it, then start watching again |
| too many false alarms | most come from someone lying down quickly: turn the camera away from the bed, and mark them |
| "already monitoring" | another Oculyx is running; only one can use the same data folder |
| "the dashboard cannot use 127.0.0.1:8780" | another program uses that port: set another `port` under `[api]` |
| `tag … 'VP80' is not supported` in the terminal | harmless: OpenCV prints it for every clip it saves |
