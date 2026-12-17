# Threat model

[Español](MODELO-DE-AMENAZAS.md)

For groups whose words are not safe on company servers, including organizers who face surveillance or violence. No software protects anyone from a determined state. Común keeps a group's words off outside servers, reduces what exists to be taken, and enforces the group's own rules about its data. It has not been audited.

## Who it protects against

| Who | Protected? |
| --- | --- |
| AI and cloud companies, data brokers | Yes. Nothing leaves the laptop. No accounts, no analytics. |
| Subpoenas or government requests to a company | Yes. No company holds a copy. |
| Someone who takes the laptop or USB stick while it is off | Yes, with `encrypt: true` (AES-256-GCM, key from the group's passphrase). In memory-only mode there is nothing to take. |
| Someone who forces out the passphrase | Partly. If the charter allows it, the facilitator can destroy the key first. That may count as destroying evidence; decide with a lawyer beforehand. |
| Someone on the Wi-Fi | Yes, with a join code, `https: true`, and controls only from the laptop. |
| Someone who takes the laptop while it runs | Partly. "Forget everything now" and auto-lock clear the meeting and the key from memory. A lab may still recover traces. |
| Spyware on phones (Pegasus has been used in Mexico) | No. A compromised phone hears the meeting anyway. This is the largest risk. |
| A participant who leaks | No. |
| Someone looking for the gathering | No. The hotspot's name is visible nearby. At the highest risk, use the room screen and no Wi-Fi. |

## High-risk settings

Start from `charters/alto-riesgo.md`: memory only, nothing kept, encrypted connection, join code, controls only from the laptop, key destruction allowed, auto-lock after 15 minutes, workshop only on the laptop.

## Beyond the software

- Phones out of the room, with the room screen (`/screen`) on a projector. Where phones are needed: GrapheneOS on a Pixel if possible, updated, in airplane mode with only Wi-Fi on, in a private tab.
- A laptop that does nothing else, with full-disk encryption and swap off, kept by someone trusted.
- A long passphrase of random words, memorized. Decide in advance who knows it and what happens if one of them is detained.
- Roles, not names, in high-risk meetings. Voices identify people too.
- Signal with disappearing messages outside meetings.
- Help: Access Now Digital Security Helpline (24 hours, in Spanish), Front Line Defenders, SocialTIC, R3D, Article 19 Mexico and Central America. Tactical Tech's Holistic Security guide helps a group assess its own risks.

## Known gaps

- No independent audit yet.
- The laptop runs ordinary Linux, or the Sala stick, which is Debian without Tails' hardening.
- Python and the models may leave text in memory until it is reused.
- "Download" in the speech model list makes this computer connect to the internet, to the fixed Hugging Face addresses in `scripts/models.txt` and nothing else. Nothing from the meeting is sent, but the connection shows that the computer runs Sala. Memory-only charters turn it off; for any high-risk meeting, download beforehand somewhere safe.
- Deleted files on flash storage can be recovered. Encryption is what protects saved files.
- No signed release has been published yet; `scripts/sign-release.sh` is ready for the first one. The installer checks the models against pinned SHA-256 fingerprints.
- A package for Morral leaves the room. The passphrase protects the file, but once someone opens it on their own device the group is trusting that person. Morral deletes each set of minutes on its date, but anyone can copy them first. The `carry` setting starts at `nothing`.
- Phones warn about the laptop's certificate, and people need practice comparing its fingerprint with the room screen.
- The group's word list is not encrypted and everyone sees it. Leave out the names of people at risk.
- Translation pairs are what someone said and what it means. They are encrypted with the samples, go only to the model on this computer, and are deleted with the sample.
- A translation add-on is trained from those pairs on the computer that runs Aprende, which sees them in memory while it trains. The add-on is encrypted on the drive and is decrypted only into memory when Sala starts. It can't forget a pair: if someone withdraws one, Sala marks the add-on and won't let the group vote for it. It holds patterns from the group's language, so treat it like the samples: if it goes in a package for Morral, it is as sensitive as what it was trained on.
- Language samples are voice recordings. They are encrypted with `encrypt: true`, and the high-risk charter turns them off.
- Training a group model (Aprende) means the computer that trains sees the decrypted samples in memory for a night. Use one the group trusts, with swap off; a compromised one could copy them. The model it writes can be compared to its report in Sala, but not checked for what it learned.
- The page keeps the facilitator key or the join code in the tab's session storage so a reload doesn't lock you out. It is gone when the tab closes, but anyone using the same open tab can still act as that person. Close the tab on a shared device. The workshop conversation lives only in the page and is sent back to the laptop with each question.
- Speaker labels are what the facilitator typed. They appear in captions, in the minutes and in a saved transcript, and the list stays in memory until the program stops or "Forget everything now". Use letters, not names, where naming someone is a risk.
- Phone keyboards and clipboards can keep workshop text. Use the workshop on the laptop for anything sensitive.
- Speech models for Indigenous languages can be confidently wrong. Communities test them first.

## Reporting a problem

Report problems privately through GitHub (Security tab, "Report a vulnerability"), not in a public issue.
