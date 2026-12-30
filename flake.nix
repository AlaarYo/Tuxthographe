{
  description = "Tuxthographe v0.5.0 — Correcteur et reformulateur IA multi-OS (Linux/NixOS + Claude / Gemini / OpenAI-compat / IA locale)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      supportedSystems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;

      mkPyEnv = pkgs:
        let
          lib = pkgs.lib;
        in
        pkgs.python3.withPackages (ps:
          [
            ps.tkinter
            ps.customtkinter
            ps.pystray
            ps.pillow
            ps.requests
            ps.httpx
            ps.cryptography
            ps.pygobject3
            ps.xlib
          ]
          ++ lib.optionals (ps ? h2) [ ps.h2 ]
          ++ lib.optionals (ps ? segno) [ ps.segno ]
          ++ lib.optionals (ps ? google-genai) [ ps.google-genai ]
        );

      mkRuntimeTools = pkgs: [
        pkgs.wl-clipboard
        pkgs.wtype
        pkgs.xdotool
        pkgs.xclip
        pkgs.xsel
        pkgs.xorg.xprop
      ];

      mkGiLibs = pkgs: [
        pkgs.gtk3
        pkgs.libayatana-appindicator
        pkgs.gobject-introspection
      ];
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          lib = pkgs.lib;
          pyEnv = mkPyEnv pkgs;
          runtimeTools = mkRuntimeTools pkgs;
          giLibs = mkGiLibs pkgs;

          tuxthographe = pkgs.stdenv.mkDerivation {
            pname = "tuxthographe";
            version = "0.5.0";
            src = ./.;

            nativeBuildInputs = [ pkgs.makeWrapper ];
            dontBuild = true;

            installPhase = ''
              mkdir -p \
                $out/share/tuxthographe \
                $out/bin \
                $out/share/applications \
                $out/share/icons/hicolor/scalable/apps \
                $out/share/icons/hicolor/256x256/apps

              cp -r main.py models_manifest.json CREDITS.md docs tuxthographe assets $out/share/tuxthographe/

              # Icônes Tux Professeur
              cp assets/tux_professor.svg $out/share/icons/hicolor/scalable/apps/tuxthographe.svg
              cp assets/tux_professor.png $out/share/icons/hicolor/256x256/apps/tuxthographe.png

              # Entrée .desktop pour lanceurs d'applications
              cat > $out/share/applications/tuxthographe.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Tuxthographe
GenericName=Correcteur IA
Comment=Assistant de correction et reformulation IA discret
Exec=tuxthographe
Icon=tuxthographe
Terminal=false
Categories=Utility;TextTools;
Keywords=orthographe;correction;reformulation;claude;gemini;ia;
EOF

              makeWrapper ${pyEnv}/bin/python3 $out/bin/tuxthographe \
                --add-flags "$out/share/tuxthographe/main.py" \
                --set-default TUXTHOGRAPHE_BIN "tuxthographe" \
                --prefix PATH : "${lib.makeBinPath runtimeTools}" \
                --prefix GI_TYPELIB_PATH : "${lib.concatMapStringsSep ":" (p: "${p}/lib/girepository-1.0") giLibs}" \
                --prefix LD_LIBRARY_PATH : "${lib.makeLibraryPath (giLibs ++ [ pkgs.xorg.libX11 ])}"
            '';

            meta = with lib; {
              description = "Assistant de correction et reformulation IA discret";
              license = licenses.mit;
              platforms = supportedSystems;
              mainProgram = "tuxthographe";
            };
          };
        in
        {
          default = tuxthographe;
        });

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.default}/bin/tuxthographe";
        };
      });

      # Module Home Manager (démarrage auto systemd --user + mise à jour via `nix flake update`)
      homeManagerModules.default = { config, lib, pkgs, ... }:
        let
          cfg = config.services.tuxthographe;
          defaultPkg = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
          argsList =
            [ "--minimized" "--provider" cfg.provider ]
            ++ cfg.extraArgs;
        in
        {
          options.services.tuxthographe = {
            enable = lib.mkEnableOption "Tuxthographe (assistant de correction IA)";
            package = lib.mkOption {
              type = lib.types.package;
              default = defaultPkg;
              description = "Paquet Tuxthographe à installer.";
            };
            provider = lib.mkOption {
              type = lib.types.enum [ "claude" "gemini" "openai_compatible" ];
              default = "claude";
              description = "Fournisseur IA utilisé au lancement.";
            };
            autoStart = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Démarrer Tuxthographe automatiquement à l'ouverture de session graphique.";
            };
            extraArgs = lib.mkOption {
              type = lib.types.listOf lib.types.str;
              default = [ ];
              description = "Arguments CLI supplémentaires passés à tuxthographe.";
            };
          };

          config = lib.mkIf cfg.enable {
            home.packages = [ cfg.package ];

            systemd.user.services.tuxthographe = lib.mkIf cfg.autoStart {
              Unit = {
                Description = "Tuxthographe — Correcteur et reformulateur IA";
                PartOf = [ "graphical-session.target" ];
                After = [ "graphical-session.target" ];
              };
              Service = {
                ExecStart = "${lib.getExe cfg.package} ${lib.escapeShellArgs argsList}";
                Restart = "on-failure";
                RestartSec = 3;
              };
              Install = {
                WantedBy = [ "graphical-session.target" ];
              };
            };
          };
        };

      # Module NixOS système (alternatif à Home Manager)
      nixosModules.default = { config, lib, pkgs, ... }:
        let
          cfg = config.programs.tuxthographe;
          defaultPkg = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
          argsList =
            [ "--minimized" "--provider" cfg.provider ]
            ++ cfg.extraArgs;
        in
        {
          options.programs.tuxthographe = {
            enable = lib.mkEnableOption "Tuxthographe (assistant de correction IA)";
            package = lib.mkOption {
              type = lib.types.package;
              default = defaultPkg;
              description = "Paquet Tuxthographe à installer.";
            };
            provider = lib.mkOption {
              type = lib.types.enum [ "claude" "gemini" "openai_compatible" ];
              default = "claude";
              description = "Fournisseur IA utilisé au lancement.";
            };
            autoStart = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Activer le service systemd --user Tuxthographe pour la session graphique.";
            };
            extraArgs = lib.mkOption {
              type = lib.types.listOf lib.types.str;
              default = [ ];
              description = "Arguments CLI supplémentaires passés à tuxthographe.";
            };
          };

          config = lib.mkIf cfg.enable {
            environment.systemPackages = [ cfg.package ];

            systemd.user.services.tuxthographe = lib.mkIf cfg.autoStart {
              description = "Tuxthographe — Correcteur et reformulateur IA";
              partOf = [ "graphical-session.target" ];
              after = [ "graphical-session.target" ];
              wantedBy = [ "graphical-session.target" ];
              serviceConfig = {
                ExecStart = "${lib.getExe cfg.package} ${lib.escapeShellArgs argsList}";
                Restart = "on-failure";
                RestartSec = 3;
              };
            };
          };
        };

      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          lib = pkgs.lib;
          pyEnv = mkPyEnv pkgs;
          giLibs = mkGiLibs pkgs;
        in
        {
          default = pkgs.mkShell {
            packages = [
              pyEnv
              pkgs.wl-clipboard
              pkgs.wtype
              pkgs.xdotool
              pkgs.xclip
              pkgs.xsel
              pkgs.xorg.xprop
              pkgs.xorg.libX11
            ] ++ giLibs;

            shellHook = ''
              export GI_TYPELIB_PATH="${lib.concatMapStringsSep ":" (p: "${p}/lib/girepository-1.0") giLibs}:$GI_TYPELIB_PATH"
              export LD_LIBRARY_PATH="${lib.makeLibraryPath (giLibs ++ [ pkgs.xorg.libX11 ])}:$LD_LIBRARY_PATH"
              echo "🐧 Environnement NixOS Tuxthographe prêt !"
              echo "   Diagnostic   : python3 main.py --diagnose"
              echo "   Installation : ./installers/nixos/install_nixos.sh"
              echo "   Lancement    : python3 main.py --provider claude"
            '';
          };
        });
    };
}
