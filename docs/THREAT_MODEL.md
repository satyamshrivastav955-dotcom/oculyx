# Threat model

Scope: a single machine in a home or small site running Oculyx, a phone or browser on the same
network, and optional alert radios. Written at P1; revised at P7 (security review).

## Assets

1. Video, keyframes and event descriptions (they show people inside a home).
2. Access to the API (live view, search, settings).
3. The ability to raise or suppress alerts (a false "all clear" is worse than a false alarm).
4. Alert content sent over transports.

## Assumptions

- The machine's disk and OS are not already compromised. Disk encryption of the OS is the user's job:
  Oculyx stores its evidence unencrypted.
- The home network is semi-trusted: guests and IoT devices may be on it.

## Threats and mitigations

| # | Threat | Mitigation | State |
|---|---|---|---|
| T1 | Anyone on the LAN opens the API | Bind `127.0.0.1` by default; any other bind requires a token of 24+ characters, enforced at config load | built, tested |
| T2 | Token guessed or leaked in logs | Token held as `SecretStr`, absent from `repr`; constant-time compare; 5 login attempts a minute; exchanged for an HttpOnly cookie. No TLS: a token sent over the network can be read there, so use a TLS proxy | built, tested; TLS is up to the user |
| T3 | Cloud exposure through telemetry | No telemetry code and no setting for it; config rejects unknown keys | built |
| T4 | Footage stolen from disk | Only short clips are kept; retention limits delete old sessions. Evidence is not encrypted: use disk encryption | partly built |
| T5 | Alert spoofing on a transport (e.g. an open HTTP endpoint on a phone) | Authenticated transports only | planned |
| T6 | Alert content leaks over radio | Mesh transports carry short text without images by default; BLE and LoRa are broadcast media, so content is minimised | planned |
| T7 | Malicious model or dataset file | Downloads limited to an allowlist of hosts, size and sha256 verified, nothing runs from `data/` | built, tested |
| T8 | Prompt injection through camera content (text on a sign read by the VLM) | VLM output is treated as untrusted text: never executed, never used to change settings, length-limited when generated, shown as plain text | built |
| T9 | Supply chain (dependencies, CI actions) | `uv.lock` committed; CI installs with `--locked`; actions pinned by major version now, by commit SHA at release | partly built |
| T11 | A website open in the same browser drives the local API (DNS rebinding, cross-site requests) | `Host` check on loopback; custom header required on every change; content security policy | built, tested |
| T10 | Identification of people | No face recognition or re-identification exists in the codebase | by design |

## Out of scope

Nation-state attackers, physical access to the machine, and cameras whose own firmware is hostile.
Users should keep cameras on an isolated VLAN with no internet route.
