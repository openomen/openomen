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

Everything works from the **desktop app** (`openomen-desktop`) or the **command line** (`openomen`). Each one works on its own, so install whichever you like, or both.

**Coming later:** manual fan curves and HP-WMI EC support.

> [!NOTE]
> OpenOMEN is community-made and not affiliated with HP. See the [disclaimer](#license-and-disclaimer).


## Contents

[Quick start](#quick-start) · [Supported laptops](#supported-laptops) · [Other ways to install](#other-ways-to-install) · [Using OpenOMEN](#using-openomen) · [Updating and uninstalling](#updating-and-uninstalling) · [FAQ](#faq) · [Contributing](#contributing)

<br>

## Quick start

Install the **desktop app**. It shows up as **OpenOMEN** in your app menu:

```bash
curl -fsSL https://raw.githubusercontent.com/openomen/openomen/main/install.sh | sudo bash -s -- --desktop
```

Or the **command line tool**, installed to `/usr/local/bin/openomen`:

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

Then install the desktop app, the command line tool, or both:

```bash
sudo apt update
sudo apt install openomen-desktop openomen
```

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
```

**Desktop app:** download `openomen-desktop-linux-x86_64.tar.gz`, then unpack it and run its installer:

```bash
tar xf openomen-desktop-linux-x86_64.tar.gz
sudo ./openomen-desktop/install.sh
```

</details>

### NixOS

The prebuilt app can't run on NixOS as it is, so run it from a clone of this repository instead:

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
| **Performance** | Fan speeds, and the Gaming / Balanced / Quiet profiles, power mode and fan mode |
| **Keyboard** | Lights on or off, and your lighting profiles |
| **System** | What works on your laptop, and a report you can copy into a bug report |

<img src="docs/screenshots/performance.png" alt="The Performance page, with fan speeds and the Gaming, Balanced and Quiet profiles" width="860">

The app runs as your normal user. When you change a setting, your system asks for your password (see the [FAQ](#faq)).

### Command line

A few common commands. Changing a setting needs root, so run those with `sudo`:

| Command | What it does |
| --- | --- |
| `openomen stats --watch` | Live fans, power mode, CPU and GPU |
| `sudo openomen fan max` | Run the fans at full speed |
| `sudo openomen fan auto` | Give fan control back to the BIOS |
| `sudo openomen power apply gaming` | Switch to the Gaming profile (also `balanced` or `quiet`) |
| `sudo openomen rgb on` | Turn the keyboard lights on |
| `openomen doctor` | Check what works on your laptop |

Every command has `--help`, and the read commands accept `--json`. The [usage guide](USAGE.md) covers every command, the JSON output and the exit codes.

<br>

## Updating and uninstalling

| Installed with | Update | Uninstall |
| --- | --- | --- |
| Install script (command line tool) | `openomen update` | `sudo rm /usr/local/bin/openomen` |
| Install script (desktop app) | The app offers updates itself | `sudo /usr/local/share/openomen-desktop/uninstall.sh` |
| APT | `sudo apt update && sudo apt upgrade` | `sudo apt remove openomen openomen-desktop` |

**Desktop app:** when a new version is out, the app asks whether to update. Choose **Update now**, or choose **Later** and use the **Update to …** button in the top bar when you're ready. Running the install script again also updates it.

**Command line tool:** if `openomen update` runs into connection or certificate problems, `openomen update --force` is a last resort. Use it at your own risk.

**Settings** live in `~/.config/openomen` and take up less than a megabyte. Uninstalling leaves them in place; delete that folder too if you want them gone.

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

The app runs as your normal user. Changing fans, power modes or keyboard lighting needs root, so for each change it asks through your system's password prompt (polkit). Only that one change runs as root, and the password is remembered for a few minutes.

</details>

<details>
<summary><b>What files does OpenOMEN create?</b></summary>

<br>

Only `~/.config/openomen`, when it saves settings such as your keyboard lighting profiles. The command line tool and the app share that folder, so your profiles show up in both.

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
