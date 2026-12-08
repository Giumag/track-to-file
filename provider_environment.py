"""Desktop-only provider state paths, separate from the real user environment."""
from __future__ import annotations

import os
import re
from pathlib import Path


def prepare_provider_environment(runtime: Path, source: dict[str, str]) -> tuple[Path, dict[str, str]]:
    """Prepare private conventional home/cache/temp paths before provider imports.

    This is not a sandbox or a complete environment allowlist. Runtime binaries,
    system proxy/TLS settings and OS session services retain their normal setup.
    """
    root = runtime.resolve() / "provider"
    home = root / "home"
    work = root / "work"
    temp = root / "tmp"
    paths = {
        "HOME": home,
        "USERPROFILE": home,
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_CACHE_HOME": home / ".cache",
        "XDG_DATA_HOME": home / ".local" / "share",
        "XDG_STATE_HOME": home / ".local" / "state",
        "DENO_DIR": home / ".cache" / "deno",
        "TMPDIR": temp,
        "TMP": temp,
        "TEMP": temp,
    }
    if os.name == "nt":
        paths.update(APPDATA=home / "AppData" / "Roaming", LOCALAPPDATA=home / "AppData" / "Local")
    for path in (root, *paths.values(), work):
        if path.resolve() != path:
            raise OSError("Provider state must not use redirected directories.")
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.resolve() != path:
            raise OSError("Provider state must not use redirected directories.")
    # Never silently import user-specific Spotify credentials or a netrc file.
    env = {key: value for key, value in source.items()
           if not key.upper().startswith("SPOTIPY_") and key.upper() not in {"NETRC", "TTF_DESKTOP_SESSION_TOKEN", "TTF_LEGACY_ROOT"}}
    env.update({key: str(path) for key, path in paths.items()})
    if os.name == "nt":
        env["HOMEDRIVE"], env["HOMEPATH"] = os.path.splitdrive(str(home))
    return work, env


def expand_host_user(value: str, home: Path, source: dict[str, str]) -> str:
    """Expand a leading tilde using the real home, not the provider home."""
    match = re.match(r"^~([^/\\]*)(?=[/\\]|$)" if os.name == "nt" else r"^~([^/]*)(?=/|$)", value)
    if not match:
        return value
    name = match[1]
    if name:
        if os.name != "nt":
            import pwd
            try:
                home = Path(pwd.getpwnam(name).pw_dir)
            except KeyError:
                return value
        else:
            current = source.get("USERNAME", "")
            if name.casefold() != current.casefold():
                if not current or home.name.casefold() != current.casefold():
                    return value
                home = home.parent / name
    return str(home) + value[match.end():]


def expand_host_path(value: str, home: Path, source: dict[str, str]) -> str:
    value = expand_host_user(value, home, source)
    pattern = r"\$\{([^}]+)\}|\$([A-Za-z0-9_]+)"
    if os.name == "nt":
        pattern += r"|%([^%]+)%"
    def replace(match):
        name = next(group for group in match.groups() if group is not None)
        return source.get(name.upper() if os.name == "nt" else name, match[0])
    return re.sub(pattern, replace, value)
