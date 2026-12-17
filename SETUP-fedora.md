# Setup on a Fedora laptop

For Fedora Workstation or an atomic edition (Bazzite, Silverblue, Aurora). 16 GB of memory or more.

## Install, once, with internet

First get the folder, into your home folder, and go into it:

```
cd ~
git clone https://github.com/rderoock/comun
cd comun
```

Then, on the host, from inside that folder:

```
scripts/install.sh            # --omnilingual adds Mixtec, O'odham and 1,600+ other languages;
                              # --better-speech installs the larger Whisper model (slower, more accurate)
```

It makes a distrobox container called `comun`, builds whisper.cpp and llama.cpp, and downloads about 3 GB of models. Allow 15 to 30 minutes. If a step fails, the commands are in the script.

## Before a meeting

Inside the container:

```
distrobox enter comun
cd ~/comun
.venv/bin/python -m comun doctor
.venv/bin/python scripts/smoke.py reunion.wav     # optional: a recording through the real models
```

## A meeting

1. Turn on the hotspot: Settings, Wi-Fi, the top-right menu, Turn On Wi-Fi Hotspot. Unplug any network cable.
2. On the host, open the port until the next restart:
   ```
   sudo firewall-cmd --zone=nm-shared --add-port=8000/tcp
   ```
3. In the container: `.venv/bin/python -m comun up --charter charter.md`
4. Phones join the hotspot and open `http://10.42.0.1:8000/`, then type the code from the facilitator's screen. The facilitator uses the `/facilitator?key=…` link the program prints.
5. For a projector, open `http://127.0.0.1:8000/screen` on the laptop.

Read the charter aloud at the start and ask for consent. Stop if anyone objects.

### A first test on your home Wi-Fi

Before you rely on the hotspot, you can try a meeting with phones on the same home Wi-Fi as the laptop. Skip the hotspot, and on the host open the port with `sudo firewall-cmd --add-port=8000/tcp`. Start Sala as in step 3 and have the phones open the `Participants` address it prints, something like `http://192.168.1.20:8000/`. Captions arrive about 5 seconds late with the default speech model, and about 10 with `--better-speech`. Put the laptop close to whoever is speaking: its microphone is the only one Sala uses, and phones are not microphones.

## Higher risk

Use `charters/alto-riesgo.md` and read [THREAT-MODEL.md](THREAT-MODEL.md) with the group first. Practice "Forget everything now" once. With https on, phones show a certificate warning; compare the fingerprint with the room screen.

## On a USB stick

Add `--charter /run/media/$USER/COMUN/charter.md --data-dir /run/media/$USER/COMUN/data`, with `encrypt: true` in that charter.

## Mixtec and other Oaxacan languages

1. With internet: `scripts/install.sh --omnilingual`
2. Ask partners which variety they speak, then find its code: `python -m comun.omni_server --list mixtec`
3. Test with the community's own voices, with consent. The easy way is the facilitator page: Language samples, record a few sentences, type what was said, then Test the model. Or with a folder of `clip.wav` and `clip.txt` pairs:
   ```
   python -m comun.omni_server --lang jmx_Latn &
   python -m comun.langtest folder
   ```
   Under 10% of letters wrong is usable; over 30% is not. The community decides.
4. List the variety in the charter's `languages` (or make it `source_language`), then `comun up`. The facilitator picks it before starting. Captions stay in Mixtec, and the facilitator writes the minutes.

## Problems

- No captions in a quiet room: add `--silence 0.003`. `--engine-output` shows the models' messages.
- Phones can't connect: run the firewall line again and check that the phone is on the hotspot.

## The two-minute video

A phone in airplane mode joins the hotspot. The rules show. Captions appear as someone speaks. The meeting ends, the minutes appear, phones vote, and the receipt shows what was kept and erased. The group adds `mixteco = Tu'un Savi` by vote and the captions change. After the meeting, the workshop drafts a letter on a phone.
