# Threat model

One computer in a home watches one camera. People open its dashboard on that computer, or on a phone or laptop in the
same network. Alerts may go to a phone. Last reviewed 2026-12-25.

## What is worth protecting

1. Pictures, clips and times that show people in their home, and when they are there.
2. The live picture and the controls of the dashboard.
3. That a fall is reported. A monitor that is silent although it should not be is worse than a false alarm.

Assumed: nobody else controls the computer or its operating system. The home network is only partly trusted, because
guests and cheap devices are in it.

## Threats

| Threat | What Oculyx does | What remains |
|---|---|---|
| Somebody in the network opens the dashboard | listens on `127.0.0.1` only; any other address needs a token of 24 characters or more, checked at start | |
| The token is guessed or leaks | five tries a minute, constant-time comparison, never logged; exchanged for a cookie that scripts cannot read and that does not contain it | **no encryption**: on an untrusted network, use an HTTPS proxy or a VPN |
| A website open in the same browser controls Oculyx | `Host` header checked (DNS rebinding), changes need a custom header (cross-site requests), strict content security policy | |
| The computer or its disk is stolen | only short clips are kept, for 30 days by default | not encrypted: use disk encryption |
| Somebody reads the alerts | nothing is sent unless turned on; HTTPS required outside the home network; no picture unless asked for; the model's sentence is never sent; redirects refused, so a token cannot reach another server | whoever runs the ntfy server can read them; run your own to avoid it |
| Somebody sends you false alerts | a long random topic name, or a token, is required | whoever knows the topic can write to it |
| The camera's password leaks | removed from every address before it is stored, shown or logged | it stays readable in `oculyx.toml` |
| A sign or screen in view tells the vision model what to answer | its text is never acted on, only shown; it cannot change settings | it could still talk the model out of a fall; the incident stays in the list |
| A model or dataset file is malicious | downloads only from listed hosts, pinned to a version, checked for size and checksum; PyTorch loads the detector without running code from the file | |
| A dependency is vulnerable | versions locked with checksums; CI fails on known vulnerabilities in Python and JavaScript packages | GitHub Actions are pinned to a version, not a commit |
| **Oculyx stops without anyone noticing** | camera, view, speed, battery and disk are watched; the camera is tried again for ever | if the program or computer stops, nobody is told: let another device check `/healthz` |

Oculyx does not recognise faces or tell who somebody is, so it cannot leak that either.

## Not covered

Attackers with physical access to the running computer, and cameras with hostile firmware. Keep network cameras away
from the internet.
