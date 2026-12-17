# Legal note

**This is engineering guidance, not legal advice.** Laws differ by country, state and setting, and
change. Read the primary text or ask a lawyer before deploying outside your own home.

## Practical rules Oculyx follows and recommends

1. **Consent and notice.** Tell people who are recorded. For visitors and staff, post a visible
   notice. For recordings made to build test sets, use the written consent form in
   [CONSENT_FORM.md](CONSENT_FORM.md).
2. **Camera placement.** Point cameras at your own property. Never at a neighbour's windows or
   garden, and never at places with an expectation of privacy (bedrooms, bathrooms, changing areas).
   Masks for private zones are a planned feature.
3. **Audio.** Oculyx does not record audio. Recording conversations is regulated more strictly than video in many places.
4. **Minimise and delete.** Short retention (default 30 days), event clips instead of continuous
   storage where possible, local storage only.
5. **No identification.** Oculyx does not identify people and makes no such claim. Do not add
   face recognition on top without a legal basis.
6. **Alerts about other people.** Messages sent over mesh radios can be received by others in range.
   Keep them short and free of names or images unless you accept that.

## India: Digital Personal Data Protection Act, 2023

- The DPDP Rules, 2025 were notified on 13 November 2025 with phased commencement; the core
  obligations in sections 3 to 17 take effect about 18 months after notification, around
  13 May 2027 ([Legal500 summary](https://www.legal500.com/intelligence/india/privacy/india's-digital-personal-data-protection-act-and-the-dpdp-rules-2025-phased-commencement-core-obligations-and-a-board-ready-compliance-strategy),
  checked 2026-11-03; read the Gazette text before relying on dates).
- Secondary sources say the Act does not apply to processing for a purely personal or domestic
  purpose. **Unverified here:** the exact section (the author believes it is in the applicability
  provision, section 3) and how it treats cameras that capture people outside the household.
- Likely consequence, as an inference only: a home user filming their own home is probably
  outside the Act, while a shop, office, clinic or residents' association that runs Oculyx is
  probably a Data Fiduciary with notice, purpose-limitation, retention and security duties.
- Oculyx helps with the engineering side: local-only processing, retention limits, encryption at
  rest, an access token, and no sharing with third parties.

## Other jurisdictions

Not researched. EU/UK GDPR, US state recording and wiretap laws, and local CCTV rules all apply
differently; the user is responsible for compliance where they deploy.

## Test recordings (project data)

Participants are adults who sign the consent form. Staged falls are performed only by healthy
young adults on a crash mat. No minors and no elderly people. Recordings stay on the local machine
and are never committed or published (enforced in `.gitignore`: `*.mp4`, `*.avi`, `*.mov`, `*.mkv`,
`data/`).
