# Sala Común

[Español](LEEME.md)

Sala is one tool in [Común](https://rderoock.github.io/proyecto-comun/en/), which centers on communities documenting their own languages.

Sala Común runs a group's meeting on a laptop the group owns, with no internet. People in the room join from their phones and see live captions, in Spanish with English underneath. At the end, the laptop drafts minutes in both languages and the group votes on them. Nothing leaves the room.

The group writes its rules in a charter: what is kept, for how long, how minutes are approved and who can take a copy. Sala follows those rules, shows a receipt after each meeting of what was kept, and lets the group change the rules by vote.

**Early prototype.** It has been tried only on the developer's own hardware (several laptops, desktops and phones), and no group has used it in a real meeting yet. See [what has been tested](#what-has-been-tested).

## Start here

The one-page [quick start](START-HERE.md) shows each way to use Sala:

- **To see it**, run the demo: a made-up meeting that saves nothing. On a Mac it is a double-click.
- **To run a meeting with no commands**, use the Sala stick: a USB stick that starts a laptop the group already has straight into Sala, without touching its disk.
- **To run it on a MacBook**, use a small travel router for the Wi-Fi ([MAC.md](MAC.md)).
- **To run it on Linux**, see [SETUP-fedora.md](SETUP-fedora.md).

## What it does

- Live captions on every phone, and labels for who is speaking, which the facilitator sets with a tap. Sala does not recognize voices.
- Minutes drafted at the end, approved by the group, and kept or deleted as the charter says.
- A private workshop outside meetings: translate, put a text in plain words, draft a letter, summarize, or ask questions. Nothing is saved.
- Answers to questions about the group's saved minutes, citing the meeting.
- A list of the group's own words (names, places, terms in its language) so captions and translations get them right.
- With each person's consent, short recordings of the group's language, to test how well Sala hears it and, with [Aprende Común](https://github.com/rderoock/aprende), to train a model that hears it better.
- An encrypted package of what the charter lets members carry (the group's words, approved minutes) for [Morral Común](https://github.com/rderoock/morral).

## Languages

Captions work in Spanish and English. With the larger language install, Sala can caption more than 1,600 languages through Meta's Omnilingual models, including Mixtec, Triqui, Zapotec and O'odham. Navajo and Hopi are not covered. For most of these languages there are captions but no translation. Test the captions on the group's own recordings before relying on them.

A group can also teach the text model its own translations, from sentences people agree to share. Speakers compare translations with and without what it learned, sentence by sentence, and only then can the group vote to use it. A few dozen sentences teach the group's words and phrasing, not the language.

## Which text model

The default text model, Qwen3 4B from Alibaba, avoids topics sensitive to the Chinese government. Others can be installed instead: Ministral 3 3B (Mistral), Olmo 3 7B (Ai2, which publishes its training data), or a Qwen3 4B with its refusals removed. Sala includes a test of how well a model keeps what was said in meetings about land defense, police violence, migration and similar subjects. In that test every model softened or left out something, so treat minutes as a draft to check.

## Safety

The charter can require a join code, encrypt the connection and saved files, keep everything in memory only, and allow emergency buttons that erase a meeting or destroy the key. Nothing logs who connected. Sala has not been audited. Before using it where people are at risk, read [THREAT-MODEL.md](THREAT-MODEL.md). Report security problems privately ([SECURITY.md](SECURITY.md)).

## What has been tested

Tried on the developer's hardware, mostly a Bazzite Linux laptop and an Android phone:
- The demo, on the laptop and on the phone.
- Two test meetings with the real models, phones joining over home Wi-Fi. Captions arrived about 5 seconds late with the smaller speech model and about 10 with the larger one. Both make mistakes with background noise or a speaker far from the microphone.
- The workshop, speaker labels, and switching speech models.

Tested only by automated checks:
- The stick without models, started in a virtual machine with Secure Boot on.
- A meeting run through the real models, and the Mac install on a GitHub Mac.
- The charter rules, saving, encryption and the threat model.

Not tried yet:
- The stick on a real laptop, including Windows laptops, which is what it is for.
- The Wi-Fi hotspots, and a meeting with more than a few phones.
- A real Mac, and Android through Termux.
- Aprende and Morral at full size.
- Anyone other than the developer setting it up or running a meeting.

If you try one of these, please open an issue and say what worked and what did not.

## Común

Sala is one of the Común tools, community-held AI on devices people already own: [Aprende](https://github.com/rderoock/aprende) trains a group's own speech model, [Morral](https://github.com/rderoock/morral) is an offline assistant for one person on Tails, and Enseña ([Serambi](https://github.com/rderoock/serambi), a prototype) is for learning a language from the people who speak it. Project site: https://rderoock.github.io/proyecto-comun/

## For the person setting it up

Install once, with internet:

```
scripts/install.sh              # --omnilingual adds the 1,600+ languages; --better-speech adds the larger speech model
```

On Fedora it builds in a distrobox container, on Ubuntu 24.04 it installs directly, and on a Mac it uses Homebrew. `--text-model=ministral-3-3b`, `olmo-3-7b` or `qwen3-4b-abliterated` picks another text model. Then, offline, for each meeting:

```
.venv/bin/python -m comun up --charter charter.md
```

**The Sala stick.** Get the image from GitHub (Actions, then `stick`, then Run workflow with "models" ticked; 30 to 40 minutes, about 6 GB, kept 14 days) or build it on Linux with Docker:

```
docker run --rm --privileged -v "$PWD":/src -w /src debian:trixie live/build.sh --models
```

Write `live/out/sala-comun.iso` to a stick of 8 GB or more with balenaEtcher or Rufus (DD mode). The laptop needs 8 GB of RAM and a processor from about 2013 or later; Secure Boot can stay on. It cannot start MacBooks with Apple chips or most Chromebooks. `--lang=en` gives an English desktop and `--timezone=America/Phoenix` suits Arizona. On the stick, the group's charter and minutes live on the group's own USB drive, encrypted; with no drive, nothing is kept after shutdown.

Charters to start from are in `charters/`. Technical notes for developers are in [CONTRIBUTING.md](CONTRIBUTING.md).

AGPL-3.0-or-later (see LICENSE). Uses whisper.cpp and llama.cpp (MIT), Qwen3 (Apache 2.0), Meta's Omnilingual ASR (Apache 2.0), and the Atkinson Hyperlegible Next typeface (SIL Open Font License).
