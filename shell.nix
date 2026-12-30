{ pkgs ? import <nixpkgs> {} }:

let
  lib = pkgs.lib;
  pyEnv = pkgs.python3.withPackages (ps:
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
  giLibs = [
    pkgs.gtk3
    pkgs.libayatana-appindicator
    pkgs.gobject-introspection
  ];
in
pkgs.mkShell {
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
  '';
}
