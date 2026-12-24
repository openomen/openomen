# Usage
All main commands support the `--help` argument to obtain information about them.

You can run `openomen -v` or `openomen --version` to see your current Binary's version.

## Fan Management
`openomen fan` is the main command for **Fan management**-

* `openomen fan max` > Puts your fans in *Max RPM mode*.
* `openomen fan auto` > Lets your EC control automatically your fan speeds (*default*).
* `openomen fan toggle` > Switch between **Auto** and **Max RPM** modes.
* `openomen fan status` > See your current fan's speeds.

## CPU Monitoring
`openomen cpu` is the main command for **CPU Monitoring.**

* Shows exact CPU Model and Speed.
* Shows Temperature using various drivers depending on your model.
* Shows your current, per-core load.

> This command allows for the `--watch` option, which allows for real-time monitoring of these stats.

## GPU Monitoring
`openomen gpu` is the main command for **GPU Monitoring.**

* Shows your GPU Model.
* Shows current Temperature, Utilization and Frequency.
* Shows VRAM and Power Draw (some NVIDIA cards with `nvidia-smi` installed).

> This command allows for the `--watch` option, which allows for real-time monitoring of these stats.

> NVIDIA cards with nvidia-smi installed get the Temperature and Utilization directly from it.

## Stats Monitoring
`openomen stats` is the main command for **Full-System Monitoring.**

* Shows Fan status (same as `openomen fan status`).
* Shows Power Profiles Information.
* Shows CPU Information (same as `openomen cpu`).
* Shows GPU Information (same as `openomen gpu`).

> This command allows for the `--watch` option, which allows for real-time monitoring of these stats.

## System Information
`openomen info` is the main command for showing **System Information.**

* Shows Kernel Information.
* Shows CPU/GPU Models.
* Shows hwmon drivers.
* Shows Platform Profiles list & support (and which interface is used).
* Shows Fan Status (hwmon path & hp-wmi status).

> This command is useful for when you have to report errors or bugs.

## Power Management
`openomen power` is the main command for **Power Management.**

* `openomen power set <profile>` > Set an active platform (power) profile.
* `openomen power apply <profile>` > Apply predefined profile templates.
* `openomen power list` > Show available profiles.
* `openomen power status` > Show the current power profile.

> On Linux 6.14+ OpenOMEN uses the hp-wmi device under `/sys/class/platform-profile/`. Older kernels fall back to `/sys/firmware/acpi/platform_profile`.

## RGB Management
`openomen rgb` is the main command for **RGB Management.**

* `openomen rgb status` > Show keyboard lighting status, profile and available profiles.
* `openomen rgb list` > Show available profiles.
* `openomen rgb set` > Set an active profile.
* `openomen rgb on|off` > Turn keyboard lights on/off.

> Right now, limited RGB support is given for Keyboards. Future updates will bring more support and features.

## Rules
`openomen rules` sets up changes the daemon makes by itself, also while nothing else is running. They need the daemon (see below).

* `openomen rules` / `openomen rules status` > Show the rules, the power source and the CPU temperature.
* `openomen rules power on --battery quiet --ac gaming` > Switch profile when you plug in or unplug. Leave out `--battery` or `--ac` to keep the current choice.
* `openomen rules power off` > Stop switching.
* `openomen rules thermal on --above 90 --below 80` > Run the fans at max once the CPU stays at 90°C, and go back to the previous fan mode once it stays at 80°C or below. Leave at least 3°C between the two so the fans don't flip back and forth.
* `openomen rules thermal off` > Turn the safety net off.

> While the safety net holds the fans at max, a fan change you make is remembered and applied once the CPU has cooled down.

## Daemon
`openomen daemon` manages **openomen-daemon**, the background service that changes settings for the command line tool and the desktop app. With it running, changes need no `sudo` and no password prompt for whoever is sitting at the laptop (remote and inactive sessions still need an admin password). It also remembers the last power mode, fan mode and keyboard lighting and applies them again at boot and after sleep. Without it, `openomen` writes the settings directly and asks for `sudo`, as before.

The install script, the desktop app's installer and the APT package set it up and start it.

* `openomen daemon status` > Whether it is installed and running, and its version.
* `sudo openomen daemon enable` > Start it now and at boot.
* `sudo openomen daemon disable` > Stop it and keep it off.
* `sudo openomen daemon install` > Set it up for this `openomen` binary (it has to be in a folder only root can change, such as `/usr/local/bin`).
* `sudo openomen daemon uninstall` > Stop it and remove its files.

> Its settings are kept in `/var/lib/openomen/state.json`. `openomen update` and app updates restart it with the new version.

## Doctor Utility
`openomen doctor` is the main command for the **Doctor Utility.**

* Shows `hp-wmi` and `hp-wmi_ec` module's status.
* Shows Fan control status.
* Shows detected Thermal Sensors.
* Shows `platform_profile` and `platform_profile_choices` availability.
* Shows GPU stats.
* Shows Battery status and `charge_control_end_threshold` availability.
* Shows RGB Control files availability.
* Shows whether openomen-daemon is running, and whether its version matches.

> This command is a diagnostic tool useful to detect errors and report them.

> It exits with `0` when fan control and power profiles both work, `1` when only one of them does, and `3` when neither does.

## Updater
`openomen update` is the main command for the **Updater.**

This command updates your **OpenOMEN Binary** to the latest version from Github Releases, then sets up or restarts the daemon with the new version.

It has integrated Checksum verification to avoid corruption or undesired downloads.

* `--force` > Direct download from the latest release (from releases/latest/download).
* `--no-verify` > Skips binary execution verification post-download. (execution + version checking)

## JSON Output and Exit Codes
The read commands (`fan status`, `cpu`, `gpu`, `stats`, `info`, `power status`, `power list`, `rgb status`, `rgb list`, `rules status`, `daemon status`, `doctor`) accept `--json`. With `--watch`, they print one JSON document per line.

Every JSON document has:

* `schema_version` > Goes up when a field is renamed or removed. New fields can appear without a bump.
* `error` > `null`, or `{"kind", "exit_code", "message", "hints"}` when the command failed. `kind` is `failed`, `unsupported` or `needs_root`.

Field names use snake_case, with the unit as a suffix (`temperature_c`, `utilization_pct`, `usage_pct`, `freq_mhz`, `vram_used_mib`, `power_w`).

Exit codes are the same with and without `--json`:

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Failed (a read or write went wrong, or the input was invalid) |
| `2` | Bad command line |
| `3` | Unsupported: the hardware, driver or kernel interface is missing |
| `4` | Needs root |
| `130` / `143` | Stopped with Ctrl+C / SIGTERM |

Stopping `--watch` with Ctrl+C, or closing its output pipe (`| head -1`), exits with `0`.
