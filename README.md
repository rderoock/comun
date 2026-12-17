# Sala Común

[Español](LEEME.md)

New to this? Start with the one-page [quick start](START-HERE.md). It has a way to try Sala with no commands.

Sala Común runs a meeting on a laptop the group owns. Phones in the room join the laptop's Wi-Fi and see live captions, Spanish with English underneath. At the end, the laptop drafts minutes in both languages and the group votes on them. The speech and language models run on the laptop, with no internet.

The group's rules live in `charter.md`: what is kept, for how long, how minutes are approved, and who can take a copy. The program enforces them, shows a receipt after every meeting, and lets the group change its rules by vote.

Sala Común is the first tool of Común, community-held AI on devices people already own. The second, [Aprende Común](https://github.com/rderoock/aprende), trains a group's own speech model on samples it keeps. The third, [Morral Común](https://github.com/rderoock/morral), is an offline assistant for one person, on a second USB stick for Tails. A fourth, Enseña Común, is an early prototype: [Serambi](https://github.com/rderoock/serambi), a phone app in which young people run sessions where the model tries a line in a community's language and a speaker corrects it. It still calls an online model unless pointed at a local server.

## Try it

```
git clone https://github.com/rderoock/comun
cd comun
python3 -m venv .venv-demo && . .venv-demo/bin/activate
pip install -r requirements.txt
python -m comun --demo
```

Demo mode plays a made-up parents' meeting with stand-in models, saves nothing (its folder is deleted when it stops), and puts a banner on every screen saying so. Use it to show people how it works. Open the two links it prints, one as facilitator and one as a participant. Each part of the page has a small "?" circle: tap it (or press Enter on it) for a short note in plain words; tap again or press Escape to close it. `--mock` is the same without the banner, for tests.

The pages are checked with axe-core in a real browser on every change (`tests/test_accessibility.py`). That finds missing labels, low contrast and keyboard traps. It does not replace watching people use it.

## Install

Once, with internet:

```
scripts/install.sh            # --omnilingual adds Mixtec, O'odham and 1,600+ other languages;
                              # --better-speech installs the larger Whisper model (slower, more accurate)
```

On Fedora it builds inside a distrobox container; on Ubuntu 24.04 it installs directly; on a Mac it uses Homebrew and Metal (see [MAC.md](MAC.md), still a prototype).

The default text model is Qwen3 4B, made by Alibaba, which avoids topics sensitive to the Chinese government. `--text-model=ministral-3-3b` (Mistral), `olmo-3-7b` (Ai2, with its training data published) or `qwen3-4b-abliterated` (Qwen with its refusals removed) install another. `scripts/politics.py` tests whether a model keeps what was said in meetings about land defense, police violence, migration and more.

Then, offline:

```
.venv/bin/python -m comun up --charter charter.md
```

[SETUP-fedora.md](SETUP-fedora.md) covers the hotspot and a first meeting.

## A stick that starts any laptop

`live/build.sh` makes a USB stick that starts a laptop the group already has, Windows or not, straight into Sala, without touching its disk. Sala keeps the group's charter and minutes on the group's own USB drive, in a folder called `comun`, and offers to set one up the first time; "Back up to another drive" copies it to a second stick, still encrypted. With no drive, nothing is kept after shutting down. At start it turns on a Wi-Fi hotspot with a random name and password, shows them, and opens the facilitator page. The person at the laptop can't become administrator.

You can get the image two ways. Either let GitHub build it: in this repository open Actions, then `stick`, then Run workflow, tick "models" and choose the desktop language (es or en). It takes roughly 30 to 40 minutes, and the image (about 6 GB) can be downloaded from the run page for 14 days. Or build it on any Linux computer with Docker and internet (on Fedora or Bazzite, Podman should take the same command in place of Docker, but that has not been tried). Then write `live/out/sala-comun.iso` to a stick of 8 GB or more with balenaEtcher, Rufus (DD mode) or dd:

```
docker run --rm --privileged -v "$PWD":/src -w /src debian:trixie live/build.sh --models
```

The laptop needs 8 GB of RAM and a processor from about 2013 or later (AVX2). Start it from the stick through its boot menu, often F12, F9 or Esc at power-on; Secure Boot can stay on. For a site in the US, `--lang=en` gives the laptop an English desktop and keyboard (Sala itself is always in both languages), and `--timezone=America/Phoenix` suits Arizona. Whenever the stick changes, CI builds it and starts it in a virtual machine with Secure Boot on. **The stick has not been started on a real laptop yet**, with or without models; see "What has been tested".

MacBooks with Apple chips can't start the stick, and Chromebooks generally can't either. A native macOS install is planned but not built: the engines run well on Apple chips, a small travel router would make the Wi-Fi network, and Sala would record through ffmpeg instead of the Linux recorders it uses now. Whether Omnilingual's speech toolkit installs on macOS still has to be checked.

## Other languages

With `--omnilingual`, Sala captions any of the 1,600+ languages Meta's Omnilingual models cover. Set `source_language` in the charter to the language's code (`python -m comun.omni_server --list odham` finds `ood_Latn`) and, for most of these languages, `target_language: none`, since the text model can't translate them. `names` gives a language the name the group uses for it. Before relying on the captions, record a few samples and run Sala's language test; Aprende can then train the group's own model. Some languages aren't covered at all, Navajo and Hopi among them.

## What else it does

- Keeps a list of the group's own words (names, places, its own language) for captions and translation.
- A workshop outside meetings: translate, put a letter in plain words, draft a letter, summarize, or ask questions in a running conversation (the last twelve turns stay in the page, nothing is saved). Reloading the page keeps you in the room; closing the tab does not.
- Speech models: under "Speech model" the facilitator can download the larger, more accurate Whisper model while the computer has internet, and switch between the models on the computer before a meeting (the larger one is slower, around 10 seconds a sentence on a laptop CPU). Only the models listed in `scripts/models.txt` can be fetched, over https, checked against their fingerprint. Memory-only charters turn downloading off. Needs `comun up`; with `comun run` the models are started by hand and the list is not shown.
- Speaker labels: Sala does not recognize voices. The facilitator keeps a short list of names or letters and taps whoever is speaking (or keys 1 to 9); each caption carries the label in force when it ended, and the minutes and any saved transcript use it. The list lives in memory only.
- Answers questions about saved minutes, citing meeting dates.
- The facilitator picks each meeting's language from those the charter lists, and can record short samples, with consent, to measure how well the speech model hears a language.
- With the charter's `training` rule and each person's consent, samples can train the group's own model with Aprende Común, on another computer, overnight. The group votes on whether to use it.
- Mixtec, Triqui, Zapotec and other Oaxacan languages through Meta's Omnilingual models. Communities check accuracy on their own recordings with `python -m comun.langtest` first.
- Translation pairs: with the charter's `translations` rule, a sample can carry its Spanish or English translation, and the person decides whether the pair may teach the text model. The workshop then shows the model the group's own translations of similar sentences when it translates. Aprende can also train a translation add-on from the pairs (20 or more; see its README). Sala loads add-ons switched off. Speakers compare the model's translations with and without one, sentence by sentence, and only then can the group vote to use it, for translation in the workshop only. An add-on from a few dozen sentences learns the group's words and phrasing, not the language; the comparison is how the group finds out what it learned.
- A package for Morral: if the charter's `carry` rule allows it, the facilitator makes one encrypted file with the group's words, approved minutes or speech models, for members to open in Morral on their own Tails. Morral deletes each set of minutes on the date the charter set. The group votes on `carry` like any other rule.

## Security

The charter can require a join code, encrypt the connection and saved files, keep everything in memory only, and allow emergency buttons that erase the meeting or destroy the key. Nothing logs who connected. Read [THREAT-MODEL.md](THREAT-MODEL.md) before using it where people are at risk. It has not been audited.

## What has been tested

Early prototype. Everything below was tried on the developer's own equipment: one Linux laptop (Bazzite, a Fedora-based system) and one Android phone. It has not been tried on other hardware, and no group has used it for a real meeting yet.

Tried, on that laptop and phone:
- The demo, in a browser on the laptop and on the phone.
- Real models: Whisper small and Whisper large-v3-turbo for speech, Qwen3-4B for translation and minutes, in two test meetings with phones joining over home Wi-Fi. Captions arrive about 5 seconds late with the small model and about 10 with the large one. The large model is more accurate, but both make mistakes with background noise or a speaker far from the laptop's microphone, and Sala does not recognize voices (the facilitator labels who speaks).
- The workshop (translate, plain words, ask), the speaker labels, and downloading and switching speech models from the page, against stand-in downloads.

Tried only by the automated tests, which run on every change with stand-in models:
- The stick without models, built by CI and started in a virtual machine with Secure Boot on.
- On request, a GitHub job installs the real models and runs a meeting through them, and another builds the Mac install on a GitHub Mac runner.
- Everything else in the page, the charter rules, saving, encryption and the threat-model checks.

Not tried at all:
- The stick on a real laptop (with or without models), and starting it on Windows laptops, which is the point of it.
- The laptop's own Wi-Fi hotspot, the stick's hotspot, and a meeting with more than a few phones.
- Macs on a real machine (`Demo.command`, `Sala.command`) and Android (Termux).
- Downloading a model over the real internet from the page.
- Aprende and Morral at full size (see their READMEs).
- Anyone but the developer setting it up or running a meeting.

Treat each of these as a test to run before you depend on it. If you try one, please open an issue and say what worked and what did not.

AGPL-3.0-or-later (see LICENSE). Uses whisper.cpp and llama.cpp (MIT), Qwen3 (Apache 2.0), Meta's Omnilingual ASR (Apache 2.0), and the Atkinson Hyperlegible Next typeface (SIL Open Font License, in `comun/static`).
