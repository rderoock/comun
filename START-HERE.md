# Sala Común: quick start

[Español](EMPIEZA-AQUI.md)

Sala Común runs a meeting on one laptop with no internet. People join from their phones, see live captions in Spanish and English, and at the end the group votes on the minutes. Nothing leaves the room. It is an early prototype. It has been tried only on the developer's own laptop (Linux) and Android phone, in test meetings, and no group has used it in a real meeting, so try it with the group before you rely on it. The README lists what has and has not been tested.

## Choose how you will use it

| I want to... | Use | Typing commands? | Time |
|---|---|---|---|
| Look at it, or show it to people | The demo | None on a Mac. A few lines elsewhere. | 5 minutes |
| Run a real meeting with no commands at all | The Sala stick | None for the person running the meeting. Someone makes the stick once. | After the stick exists, 5 minutes to start |
| Run a real meeting on a MacBook | `Sala.command` and a travel router | One setup, once, with internet. Then none. | Setup about an hour |
| Run a real meeting on Linux | Terminal | Yes | Setup about 30 minutes |

## 1. The demo

It plays a made-up parents' meeting. It saves nothing and a banner on every screen says it is a demo.

**On a Mac:** download this folder (on GitHub: green Code button, Download ZIP, then open the zip). Double-click `Demo.command`. The first time macOS may say it cannot open the file: right-click the file, choose Open, then Open again. The first run needs internet for a minute. After that, your browser opens the demo by itself. Close the Terminal window to stop it.

**On Linux or anywhere else:** open a terminal and type these five lines. The first two download the folder and go into it. Every later command must be run from inside that folder.

```
git clone https://github.com/rderoock/comun
cd comun
python3 -m venv .venv-demo && . .venv-demo/bin/activate
pip install -r requirements.txt
python -m comun --demo
```

The page prints two links. Open one as the facilitator and one as a participant. Every part of the page has a small "?" circle that explains it in plain words.

## 2. The Sala stick (no commands at the meeting)

A USB stick of 8 GB or more starts a laptop the group already has, Windows or not, straight into Sala. It does not touch the laptop's disk. It makes its own Wi-Fi network and shows the name and password on the screen.

**Making the stick** happens once and is the one technical step. Someone gets the file, either from GitHub (Actions, then `stick`, then Run workflow with "models" ticked; about 30 to 40 minutes, a 6 GB download) or by building it on a Linux computer with Docker (`live/build.sh`, see the README), then writes it to the stick with balenaEtcher or Rufus, which have buttons and no commands. The stick has not yet been started on a real laptop (CI has only booted a no-models copy in a virtual machine), so expect to troubleshoot the first time, and it cannot start MacBooks with Apple chips or most Chromebooks.

**Running a meeting:**

1. Plug the stick into the laptop and turn it on. Press the boot menu key as it starts (often F12, F9 or Esc) and choose the stick.
2. Wait a few minutes. Sala opens a page for the facilitator and shows the Wi-Fi name, password, web address and the code for phones.
3. Everyone joins that Wi-Fi on their phones, opens the address and types the code.
4. To keep the charter and minutes between meetings, plug in the group's own USB drive. Sala offers to set it up the first time. With no drive, nothing is kept after shutdown.

## 3. A MacBook with a travel router

One setup, once, with internet. Download the folder as above, open Terminal (Applications, Utilities), type `cd ` with a space, drag the folder into the window, press Return, then type:

```
scripts/install.sh
```

It takes a while and downloads several gigabytes. After that, no commands: double-click `Sala.command`. It asks which rules to use, starts Sala and opens the facilitator page.

At the meeting, a Mac cannot be a hotspot, so use a small travel router with nothing plugged into its internet port. Join the router's Wi-Fi from the Mac, start Sala, and phones join the same Wi-Fi. If macOS asks whether to allow the microphone or incoming connections, say yes. Full details: [MAC.md](MAC.md).

## 4. Linux

See [SETUP-fedora.md](SETUP-fedora.md). This route uses the terminal for setup and for each meeting.

## The meeting, step by step

1. **Set up the room.** Laptop plugged in, nothing connected to the internet.
2. **Start Sala** by one of the routes above and open the facilitator page. Keep that link private.
3. **Phones join** the Wi-Fi, open the address and type the code. A projector or second screen can show the room page.
4. **Read the charter aloud** (the group's rules: what is kept, for how long, who may copy it) and ask for consent. Stop if anyone objects.
5. **Press Start and hold the meeting.** Captions appear on every phone. Sala cannot tell voices apart, and the microphone is the laptop's, so seat the laptop near whoever is speaking. If you want names on the captions, the facilitator adds names (or letters) under "Who is speaking" and taps whoever has the floor, or presses 1 to 9.
6. **Press "End and draft minutes".** Sala drafts minutes in both languages. The group reads and votes on them.
7. **Read the receipt** Sala shows: what was saved and what was not.
8. **Shut down.** The stick keeps nothing unless the charter and a group drive say so.

## If something goes wrong

- **Phones cannot open the address.** Check that they are on the same Wi-Fi as the laptop, not their mobile data. On a travel router, turn off the setting often called AP isolation.
- **No captions.** Check that the laptop's microphone is allowed and is the one you want. On a Mac, macOS asks the first time.
- **Wrong language.** The facilitator picks the meeting's language before starting.
- **The stick will not start the laptop.** Try the other boot key, and check it is not a Chromebook or an Apple-chip Mac.
- **Anything else.** Open an issue on GitHub, or use the doctor check from a terminal: `.venv/bin/python -m comun doctor`.

## Words

- **Charter:** the group's written rules for what Sala may do. The group votes to change it.
- **Facilitator:** the person running the meeting. Only they see the control page.
- **Receipt:** a plain list, printed after each meeting, of what was saved and what was not.

Before using Sala where people are at risk, read [THREAT-MODEL.md](THREAT-MODEL.md). It has not been audited.
