<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="branding/openomen-logo-dark.svg">
  <img src="branding/openomen-logo-light.svg" alt="OpenOMEN" width="420">
</picture>



**Fans, power modes and keyboard lighting for HP OMEN and Victus laptops on Linux.**<br>
A free, open-source alternative to OMEN Gaming Hub, as a desktop app and a command line tool.

<br>

[![Latest Release](https://img.shields.io/github/v/release/openomen/openomen?label=release)](https://github.com/openomen/openomen/releases/latest)
[![APT](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fopenomen.github.io%2Fapt%2Fdists%2Fstable%2Fmain%2Fbinary-amd64%2FPackages&search=Version%3A%20(.%2B)&replace=v%241&label=apt&logo=debian)](#apt-debian-and-ubuntu)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-green.svg)](LICENSE)
[![Discord](https://img.shields.io/discord/1496418617716375615?label=discord&logo=discord&refresh=1)](https://discord.gg/UHQ5cztbUj)
[![Stars](https://img.shields.io/github/stars/openomen/openomen?style=social)](https://github.com/openomen/openomen/stargazers)

[Website](https://openomen.github.io/) · [Wiki](https://github.com/openomen/openomen/wiki) · [Discord](https://discord.gg/UHQ5cztbUj) · [Report a bug](https://github.com/openomen/openomen/issues)

<br>

<img src="docs/screenshots/overview.png" alt="The OpenOMEN desktop app, showing CPU and GPU temperatures, fan speeds and the current profile" width="860">

</div>

<br>

## What it does

| | |
| --- | --- |
| **Fans** | Switch between automatic and full-speed fans, and watch both fan speeds live. |
| **Power modes** | Pick Gaming, Balanced or Quiet, or set the power mode and fan mode on their own. |
| **Live stats** | CPU and GPU temperatures, per-thread load, GPU load, video memory and power draw. |
| **Keyboard lighting** | Turn the lights on or off and switch between lighting profiles (on laptops whose driver supports it). |
| **Automatic** | Your power mode, fans and lighting come back after a reboot or sleep. Switch profile when you plug in or unplug, and run the fans at max when the CPU gets too hot. |

Everything works from the **desktop app** (`openomen-desktop`) or the **command line** (`openomen`). A small background service, **openomen-daemon**, makes the changes for both, so you don't need `sudo` or a password at your own laptop. The installers set it up for you.

**Coming later:** manual fan curves and HP-WMI EC support.

> [!NOTE]
> OpenOMEN is community-made and not affiliated with HP. See the [disclaimer](#license-and-disclaimer).


## Contents

[Quick start](#quick-start) · [Supported laptops](#supported-laptops) · [Other ways to install](#other-ways-to-install) · [Using OpenOMEN](#using-openomen) · [The daemon](#the-daemon) · [Updating and uninstalling](#updating-and-uninstalling) · [FAQ](#faq) · [Contributing](#contributing)

<br>

## Quick start

Install the **desktop app**. It shows up as **OpenOMEN** in your app menu, and comes with the command line tool and the daemon:

```bash
curl -fsSL https://raw.githubusercontent.com/openomen/openomen/main/install.sh | sudo bash -s -- --desktop
```

Or only the **command line tool** and the daemon, installed to `/usr/local/bin/openomen`:

```bash
curl -fsSL https://raw.githubusercontent.com/openomen/openomen/main/install.sh | sudo bash
```

Then check what your laptop supports:

```bash
openomen doctor
```

Using Debian or Ubuntu? [Install with APT](#apt-debian-and-ubuntu) instead, so updates come with the rest of your system. On NixOS, see [NixOS](#nixos).

<br>

## Supported laptops

These have been tested and work without model-specific issues:

| Laptop | Works since |
| --- | :---: |
| HP OMEN 15 | v0.1 |
| HP OMEN 16 | v0.1 |
| HP OMEN 17 | v0.1 |
| HP OMEN X 2S | v0.1 |
| Victus 15 (15-fb0xxx) | v0.1 |
| Victus 16 (16-ap0xxx) | v0.1 |
| Victus 16 (16-r0xxx) | v0.1 |
| Victus 17 (17z-db100) | v0.1 |

Most OMEN and Victus laptops are built the same way, so models that aren't listed often work too. Firmware differs between models, though, so it isn't guaranteed. **Tried it on another model?** [Let us know](https://github.com/openomen/openomen/issues) how it went and we'll add it to the list.

**Linux:** tested on kernels 5.14 to 7.1, on Arch Linux, CachyOS, NixOS 26.05 and Ubuntu 22.04, 24.04 and 26.04 LTS. Other distributions should work as long as the kernel's `hp-wmi` driver is available. Power modes need Linux 5.16 or newer; some newer models need a newer kernel.

<br>

## Other ways to install

### APT (Debian and Ubuntu)

For 64-bit (`amd64`) systems. Add the repository's key and the repository:

```bash
sudo install -d -m 755 /etc/apt/keyrings
curl -fsSL https://openomen.github.io/apt/openomen-archive.asc | sudo gpg --dearmor -o /etc/apt/keyrings/openomen.gpg > /dev/null
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/openomen.gpg] https://openomen.github.io/apt stable main" | sudo tee /etc/apt/sources.list.d/openomen.list > /dev/null
```

Then install the desktop app (which brings the command line tool and the daemon along), or only the command line tool:

```bash
sudo apt update
sudo apt install openomen-desktop   # or: sudo apt install openomen
```

The `openomen` package sets up and starts the daemon, and restarts it when it's upgraded.

### Manual download

<details>
<summary>Download a release yourself instead of using the install script</summary>

<br>

From the [latest release](https://github.com/openomen/openomen/releases/latest):

**Command line tool:** download `openomen`, then put it on your `$PATH`:

```bash
sudo mv openomen /usr/local/bin/
sudo chmod +x /usr/local/bin/openomen
openomen --version
sudo openomen daemon install
```

The last command sets up and starts the daemon. Leave it out if you'd rather use `sudo` for every change.

**Desktop app:** download `openomen-desktop-linux-x86_64.tar.gz`, then unpack it and run its installer (it installs the command line tool and the daemon too):

```bash
tar xf openomen-desktop-linux-x86_64.tar.gz
sudo ./openomen-desktop/install.sh
```

</details>

### NixOS

The prebuilt binaries can't run on NixOS as they are, and the daemon can't install itself there, so add it to your system configuration instead. The module in [`nix/openomen-daemon.nix`](nix/openomen-daemon.nix) sets up the daemon and the `openomen` command.

With flakes, add the repository as an input in `flake.nix` and import the module (pass `inputs` to your modules through `specialArgs`):

```nix
inputs.openomen = { url = "github:openomen/openomen"; flake = false; };
```

```nix
imports = [ "${inputs.openomen}/nix/openomen-daemon.nix" ];
```

Without flakes, import it in `configuration.nix`:

```nix
imports = [ "${builtins.fetchTarball "https://github.com/openomen/openomen/archive/main.tar.gz"}/nix/openomen-daemon.nix" ];
```

Then rebuild (`sudo nixos-rebuild switch`). To update, update the input (`nix flake update openomen`) and rebuild.

The desktop app runs from a clone of this repository, and makes its changes through the daemon:

```bash
nix-shell --run ./openomen-desktop
```

<br>

## Using OpenOMEN

### Desktop app

Open **OpenOMEN** from your app menu. It has four pages:

| Page | What's on it |
| --- | --- |
| **Overview** | CPU and GPU temperatures, fan speeds, and your current profile at a glance |
| **Performance** | Fan speeds, the Gaming / Balanced / Quiet profiles, power mode and fan mode, and the automatic rules |
| **Keyboard** | Lights on or off, and your lighting profiles |
| **System** | What works on your laptop, and a report you can copy into a bug report |

<img src="docs/screenshots/performance.png" alt="The Performance page, with fan speeds and the Gaming, Balanced and Quiet profiles" width="860">

The app runs as your normal user and makes its changes through openomen-daemon, so you aren't asked for a password. If the daemon isn't running, your system asks for your password instead (see the [FAQ](#faq)).

### Command line

A few common commands. With openomen-daemon running, changing a setting needs no `sudo`; without it, `openomen` asks for `sudo` itself:

| Command | What it does |
| --- | --- |
| `openomen stats --watch` | Live fans, power mode, CPU and GPU |
| `openomen fan max` | Run the fans at full speed |
| `openomen fan auto` | Give fan control back to the BIOS |
| `openomen power apply gaming` | Switch to the Gaming profile (also `balanced` or `quiet`) |
| `openomen rgb on` | Turn the keyboard lights on |
| `openomen rules power on --battery quiet --ac balanced` | Quiet on battery, Balanced when plugged in |
| `openomen rules thermal on --above 90 --below 80` | Fans to max at 90°C, back at 80°C |
| `openomen doctor` | Check what works on your laptop |

Every command has `--help`, and the read commands accept `--json`. The [usage guide](USAGE.md) covers every command, the JSON output and the exit codes.

### The daemon

**openomen-daemon** is a small service that runs as root in the background. The installers set it up and start it, and it starts with your laptop from then on. It does three things:

- **Makes changes for you.** The app and `openomen` ask the daemon to change fans, power modes and lighting, so you don't need `sudo` or a password at your own laptop. Anyone else (over SSH, or another user's session) is asked for an admin password.
- **Remembers your settings.** Your last power mode, fan mode and keyboard lighting come back after a reboot and after sleep.
- **Runs the automatic rules.** Switch profile when you plug in or unplug, and run the fans at max when the CPU gets too hot. Turn them on from the **Performance** page or with `openomen rules`.

The temperature safety net waits for two hot readings in a row before it acts, so a short spike doesn't set the fans off. While it holds the fans at max, a fan change you make is saved and applied once the CPU has cooled down. The daemon only checks temperatures and the charger while a rule is on.

| Command | What it does |
| --- | --- |
| `openomen daemon status` | Is it installed, running and started at boot? |
| `openomen rules status` | The rules, and whether the safety net is holding the fans right now |
| `sudo openomen daemon disable` | Stop it and keep it off; OpenOMEN asks for your password again |
| `sudo openomen daemon enable` | Start it again, now and at boot |
| `sudo openomen daemon install` | Set it up for this `openomen` (the installers already do this) |
| `sudo openomen daemon uninstall` | Stop it and remove its service and policy files; your saved settings stay. From APT, use `sudo apt remove openomen` instead |
| `journalctl -u openomen-daemon` | What it did: settings restored, rules applied, safety net on or off |

Without the daemon, everything except the automatic rules and restoring settings still works: `openomen` uses `sudo`, and the app asks for your password. See [Rules](USAGE.md#rules) and [Daemon](USAGE.md#daemon) in the usage guide for every option.

<br>

## Updating and uninstalling

| Installed with | Update | Uninstall |
| --- | --- | --- |
| Install script (command line tool) | `openomen update` | `sudo openomen daemon uninstall && sudo rm /usr/local/bin/openomen` |
| Install script (desktop app) | The app offers updates itself | `sudo /usr/local/share/openomen-desktop/uninstall.sh` |
| APT | `sudo apt update && sudo apt upgrade` | `sudo apt remove openomen openomen-desktop` |
| NixOS module | Update the input and rebuild | Remove the import and rebuild |

**Desktop app:** when a new version is out, the app asks whether to update. Choose **Update now**, or choose **Later** and use the **Update to …** button in the top bar when you're ready. Running the install script again also updates it.

**Command line tool:** if `openomen update` runs into connection or certificate problems, `openomen update --force` is a last resort. Use it at your own risk.

**Settings** live in `~/.config/openomen` (lighting profiles) and `/var/lib/openomen` (the daemon's saved settings and rules), and take up less than a megabyte. Uninstalling leaves them in place; delete those folders too if you want them gone.

**Desktop app:** uninstalling it also removes the `openomen` command and the daemon that its installer added.

<br>

## FAQ

<details>
<summary><b>How does OpenOMEN work?</b></summary>

<br>

It talks to your laptop's embedded controller, the chip that runs the fans, keyboard lighting and power modes, through `hp-wmi`, a driver that's part of the Linux kernel.

</details>

<details>
<summary><b>Why does the app ask for my password?</b></summary>

<br>

Usually it doesn't. Changing fans, power modes or keyboard lighting needs root, and the app runs as your normal user, so it asks openomen-daemon (which runs as root) to make the change. polkit lets whoever is sitting at the laptop do that without a password. Over SSH, or from a session that isn't the active one, it asks for an admin password.

If the daemon isn't running (`openomen daemon status` tells you), the app asks for your password through your system's password prompt for each change instead. Only that one change runs as root, and the password is remembered for a few minutes. Start the daemon with `sudo openomen daemon enable`.

</details>

<details>
<summary><b>What files does OpenOMEN create?</b></summary>

<br>

`~/.config/openomen`, when it saves settings such as your keyboard lighting profiles. The command line tool and the app share that folder, so your profiles show up in both. The daemon keeps its saved settings and rules in `/var/lib/openomen/state.json`.

The daemon comes with a systemd service (`/etc/systemd/system/openomen-daemon.service`, or `/usr/lib/systemd/system` from APT), a D-Bus policy (`/usr/share/dbus-1/system.d/io.github.openomen.Daemon.conf`) and a polkit policy (`/usr/share/polkit-1/actions/io.github.openomen.daemon.policy`).

The desktop app also installs a menu entry, an icon, and a polkit policy (`/usr/share/polkit-1/actions/io.github.openomen.desktop.policy`) next to its binary.

</details>

<details>
<summary><b>Is it safe to use?</b></summary>

<br>

OpenOMEN doesn't collect any data. It only goes online to check for updates (the desktop app) or when you run `openomen update`. Some laptops can still misbehave when their embedded controller is changed. If that happens to you, report it and get help on the [Discord server](https://discord.gg/UHQ5cztbUj).

</details>

<details>
<summary><b>My laptop isn't listed. Will it work?</b></summary>

<br>

Probably. Run `openomen doctor` (or open the app's **System** page) to see what works, and [tell us](https://github.com/openomen/openomen/issues) how it went.

</details>

<br>

## Contributing

Contributions are welcome: code, documentation, bug reports, or testing on hardware we haven't tried yet.

1. Fork the repository and create a branch (`git checkout -b feature/my-feature`)
2. Commit your changes
3. Open a pull request that says what you changed and why

For bigger changes, please [open an issue](https://github.com/openomen/openomen/issues) first so we can talk it through before you put in the work. Bug reports and feature requests are just as valuable as code.

**Questions or just want to chat?** Join the [Discord server](https://discord.gg/UHQ5cztbUj).

<br>

## License and disclaimer

OpenOMEN is free software under the [GPL-3.0 license](LICENSE).

OpenOMEN is an independent project and is **not affiliated with, endorsed by, or sponsored by HP Inc.** "OMEN" and "Victus" are trademarks of HP Inc., used here only to say which laptops OpenOMEN works with.

The software is provided **as is**, without warranty of any kind. By using it, you accept that:

- you are responsible for any damage to your device,
- changing how your hardware behaves may void your warranty,
- the authors and contributors aren't liable for anything that results from using it.

**Use it at your own risk.**
