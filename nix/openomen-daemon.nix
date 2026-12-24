# NixOS module: openomen-daemon and the `openomen` command, built from this
# repository's source. The prebuilt release binaries don't run on NixOS, and
# `openomen daemon install` can't write to /usr/share there, so this module
# sets up the same service, D-Bus policy and polkit action instead.
#
# With flakes:
#   inputs.openomen = { url = "github:openomen/openomen"; flake = false; };
#   imports = [ "${inputs.openomen}/nix/openomen-daemon.nix" ];
#
# Without flakes:
#   imports = [ "${builtins.fetchTarball "https://github.com/openomen/openomen/archive/main.tar.gz"}/nix/openomen-daemon.nix" ];
{ pkgs, ... }:
let
  src = ../src;   # only src/ is copied into the store
  files = "${src}/openomen/daemon/files";
  python = pkgs.python3.withPackages (ps: [ ps.jeepney ]);

  # `openomen`, the command line tool, running from the store copy.
  openomen = pkgs.writeTextFile {
    name = "openomen";
    executable = true;
    destination = "/bin/openomen";
    text = ''
      #!${python}/bin/python
      import sys
      sys.path.insert(0, "${src}")
      from openomen.cli import main
      sys.exit(main())
    '';
  };

  policies = pkgs.runCommand "openomen-daemon-policies" { } ''
    install -Dm644 ${files}/io.github.openomen.Daemon.conf $out/share/dbus-1/system.d/io.github.openomen.Daemon.conf
    install -Dm644 ${files}/io.github.openomen.daemon.policy $out/share/polkit-1/actions/io.github.openomen.daemon.policy
  '';
in
{
  services.dbus.packages = [ policies ];
  environment.systemPackages = [ openomen policies ];
  security.polkit.enable = true;

  # Same as files/openomen-daemon.service.in, minus ProtectSystem/ProtectHome
  # (not needed for a binary in the read-only store).
  systemd.services.openomen-daemon = {
    description = "OpenOMEN hardware daemon (fans, power mode, keyboard lighting)";
    documentation = [ "https://github.com/openomen/openomen" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      Type = "dbus";
      BusName = "io.github.openomen.Daemon";
      ExecStart = "${openomen}/bin/openomen daemon run";
      Restart = "on-failure";
      RestartSec = 2;
      StateDirectory = "openomen";
      NoNewPrivileges = true;
      PrivateTmp = true;
      PrivateNetwork = true;
      RestrictAddressFamilies = "AF_UNIX";
      LockPersonality = true;
    };
  };
}
