# Sala Común on a Mac

[Español](MAC-es.md)

Sala runs on a MacBook with macOS 14 or later. Apple silicon (M1 or newer) is best: the speech and text models use the Mac's GPU. Intel Macs should run Spanish and English, more slowly and untested, but cannot run the Omnilingual models (Mixtec, O'odham and the rest).

This is a native install, tested so far only in the automated Mac build on GitHub, not yet in a room. Until someone has run a real meeting on a Mac, treat it as a prototype.

## Install

Once, with internet, in Terminal:

```
xcode-select --install
git clone https://github.com/rderoock/comun && cd comun
scripts/install.sh            # add --omnilingual for Mixtec, O'odham and 1,600+ other languages
```

The installer uses [Homebrew](https://brew.sh) for cmake, ffmpeg and Python 3.12, builds whisper.cpp and llama.cpp with Metal, and downloads the models. It takes a while (the engines compile) and several GB of disk.

If you downloaded a zip instead of cloning, macOS marks the files as downloaded from the internet and will refuse to open `Sala.command`. Run `xattr -dr com.apple.quarantine .` in the folder first.

## Run a meeting

Double-click `Sala.command`. It asks for the group's rules (or finds a drive with a folder called `comun`), starts Sala, opens the facilitator page and shows the address and code for phones. Close the Terminal window to stop.

The first time, macOS asks whether Terminal may use the microphone and whether Python may accept incoming connections. Answer yes to both, or phones and the microphone will not work.

## Wi-Fi for the phones

A Mac cannot be both on a network and a hotspot for it, the way the Linux stick is. Use a small travel router instead (any inexpensive one). Plug nothing into its internet port.

1. Power the router and join its Wi-Fi from the Mac.
2. Start Sala. It prints an address like `http://192.168.8.23:8001/`.
3. Phones join the same Wi-Fi and open that address, then type the code.

Nothing needs internet at the meeting, and with the router's internet port empty, nothing can reach out. A router at a school or office that is already connected to the internet also works, but then anyone on that network could try to open the address, so keep the join code on.

If phones cannot reach the address, check that the Mac's firewall allows Python (System Settings, Network, Firewall) and that the router does not isolate clients from each other; the setting is often called AP isolation.

## What differs from Linux

Memory-only meetings (charters with `memory_only`) keep their data on a 256 MB RAM disk that Sala makes and removes. If it cannot make one, it falls back to an encrypted folder in the system's temporary files, which can reach the disk. The doctor command (`.venv/bin/python -m comun doctor`) reports whether FileVault is on; turn it on for any meeting that matters.

If Sala is killed hard (power loss, `kill -9`), the speech and text engines can keep running until you quit them in Activity Monitor. Linux stops them with the parent; macOS has no equivalent.

Pick a different microphone with `COMUN_MIC`, for example `COMUN_MIC=":1" ./Sala.command`. List the inputs with `ffmpeg -f avfoundation -list_devices true -i ""`.
