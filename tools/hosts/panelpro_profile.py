#!/usr/bin/env python3
"""The JMRI profile steps of a PanelPro wrapper run on this Mac (tools/hosts/panelpro_session.sh).

  check-profile   stop unless the profile.xml to patch is the profile JMRI will start, and print its
                  user files folder. A profile other than the live one must have its own user files.
  checkout-scripts  copy tables.xml with its preference:jython/ scripts pointed at this checkout's own
  quiet-startup   switch off every Start Up item that runs code, except the allowlist below
  backup / seal   copy profile.xml to <profile.xml>.hart-run.bak; after patching, record the patched
                  file's hash in <profile.xml>.hart-run.sha256
  restore         put the backup back and remove it and the hash
  jmri-running    exit 0 while PanelPro, DecoderPro, DispatcherPro or CATS runs (hartlib's check), 1 while none
                  does, 2 (printing "unknown") when the check cannot say

After a wrapper was killed with SIGKILL, quit the PanelPro it left, then

    python3 tools/hosts/panelpro_profile.py restore --profile <profile.xml>

restore refuses while JMRI or CATS runs, and when profile.xml is neither the patched file the
run sealed nor the backup (something else changed it since). --force restores anyway and says
what it overwrote.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402
from hartlib.layout import tables  # noqa: E402
from hartlib.control import jmri_profile  # noqa: E402

LIVE_PROFILE_ID = "My_JMRI_Railroad.3ef75bfd"
BACKUP_SUFFIX = ".hart-run.bak"
SEAL_SUFFIX = ".hart-run.sha256"
USER_FILES_KEY = "jmri-implementation.user-files"

# Start Up items that stay on during a wrapper run. Everything else that runs code is switched
# off: scripts (they publish over MQTT, take STS moves, run dropped-in commands), actions (the web,
# WiThrottle and simple servers let other devices drive the layout) and route triggers.
ALLOWED_SCRIPTS = ("hide_cats_desk_windows.py",)  # hides CATS desk windows; touches no beans
ALLOWED_ACTIONS = (
    "apps.SystemConsoleAction",
    "jmri.jmrit.powerpanel.PowerPanelAction",
    "jmri.jmrit.analogclock.AnalogClockAction",
)
# Items that run nothing at start: file loads (tables, panels), buttons, pauses.
INERT_CLASSES = ("PerformFileModelXml", "ScriptButtonModelXml", "StartupPauseModelXml")

SAFE_PATH = re.compile(r"[A-Za-z0-9._/@+=,:-]+")
_TAG = re.compile(r"<perform\b[^>]*>")
JYTHON_LIST = "tools/hosts/pi/jython_scripts.txt"  # what a deploy installs into preference:jython
_JYTHON_REF = re.compile(r'preference:jython/([^<>"]+)')


class ProfileError(Exception):
    """A profile step refused or failed; main() prints the message and exits 1."""


def live_profile_dir() -> Path:
    return Path.home() / "Library/Preferences/JMRI/My_JMRI_Railroad.jmri"


def live_user_files() -> Path:
    return Path.home() / "JMRI_UserFiles"


def mqtt_brokers(profile: Path) -> list[str]:
    # why: JMRI reads a node folder's profile.xml in place of the shared one on that computer, so both are listed
    found = []
    for path in [profile, *sorted(profile.parent.glob("*/profile.xml"))]:
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as exc:
            raise ProfileError(f"cannot read the MQTT connection in {path}: {exc}") from exc
        for conn in root.iter():
            if conn.tag.rsplit("}", 1)[-1] != "connection" or ".mqtt." not in conn.get("class", ""):
                continue
            if conn.get("disabled", "no") != "yes":
                where = path.relative_to(profile.parent.parent)
                found.append(f"{conn.get('address', '?')}:{conn.get('port', '?')} ({where})")
    return found or ["no enabled MQTT connection"]


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return m.group(1) if m else None


def _allowed(tag: str) -> bool:
    cls = _attr(tag, "class") or ""
    name = _attr(tag, "name") or ""
    if cls.rsplit(".", 1)[-1] in INERT_CLASSES:
        return True
    if cls.endswith("PerformScriptModelXml"):
        return _basename(name) in ALLOWED_SCRIPTS
    if cls.endswith("PerformActionModelXml"):
        return name in ALLOWED_ACTIONS
    return False


def _basename(name: str) -> str:
    return re.split(r"[/:\\]", name)[-1]


def quiet_startup(profile: Path, run_script: str) -> list[str]:
    """Switch off every enabled Start Up item outside the allowlist, then add run_script (enabled).

    An earlier entry for run_script is replaced, so the run's script always starts. Fails if any
    item that runs code is still enabled afterwards, other than the allowlist and run_script.
    """
    text = profile.read_text(encoding="utf-8")
    run_base = _basename(run_script)
    notes = []
    out, last = [], 0
    for m in _TAG.finditer(text):
        tag = m.group(0)
        if 'enabled="yes"' in tag and not _allowed(tag):
            out.append(text[last : m.start()] + tag.replace('enabled="yes"', 'enabled="no"'))
            last = m.end()
            notes.append(f"off: {_attr(tag, 'name')}")
    text = "".join(out) + text[last:]
    text, removed = re.subn(
        r'\n?[ \t]*<perform\b[^>]*\bname="(?:[^"]*[/:])?' + re.escape(run_base) + r'"[^>]*/>', "", text
    )
    loads = [
        name
        for t in _TAG.findall(text)
        if "PerformFileModelXml" in t and (name := _attr(t, "name")) is not None and name.endswith("tables.xml")
    ]
    if len(loads) != 1:
        raise ProfileError(f"{profile}: expected one tables load in Start Up, found {len(loads)}")
    profile.write_text(text, encoding="utf-8")
    jmri_profile.insert_after(profile, run_script, loads[0])
    text = profile.read_text(encoding="utf-8")
    still = [
        t
        for t in _TAG.findall(text)
        if 'enabled="no"' not in t and not _allowed(t) and _basename(_attr(t, "name") or "") != run_base
    ]
    if still:
        raise ProfileError(f"{profile}: a Start Up item could not be switched off: {still[0]}")
    runs = [t for t in _TAG.findall(text) if _basename(_attr(t, "name") or "") == run_base and 'enabled="yes"' in t]
    if len(runs) != 1:
        raise ProfileError(f"{profile}: {run_base} is not in Start Up exactly once, enabled")
    notes.append(f"run: {run_script}" + (" (replaced an earlier entry)" if removed else ""))
    return notes


def checkout_scripts(source: Path, out: Path) -> list[str]:
    """Write `source` (a tables.xml) to `out` with every preference:jython/ script named at its path in this
    checkout: preference: holds the last deploy's copies, which need not match the tables being tested.

    Refuses a script JYTHON_LIST does not install or the checkout does not hold: no deploy would put it there.
    """
    rows = (line.split() for line in (root.REPO_ROOT / JYTHON_LIST).read_text(encoding="utf-8").splitlines())
    listed = {Path(r[1]).name: root.REPO_ROOT / r[1] for r in rows if len(r) == 2 and not r[0].startswith("#")}
    used: set[str] = set()

    def swap(m: re.Match[str]) -> str:
        script = listed.get(m.group(1))
        if script is None or not script.is_file():
            raise ProfileError(
                f"{source} runs preference:jython/{m.group(1)}, which {JYTHON_LIST} does not install from this checkout"
            )
        used.add(f"checkout script: {script}")
        return escape(str(script))

    out.write_bytes(_JYTHON_REF.sub(swap, source.read_bytes().decode("utf-8")).encode("utf-8"))
    return sorted(used)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def backup_path(profile: Path) -> Path:
    return profile.with_name(profile.name + BACKUP_SUFFIX)


def seal_path(profile: Path) -> Path:
    return profile.with_name(profile.name + SEAL_SUFFIX)


def recovery_command(profile: Path) -> str:
    return f"python3 {Path(__file__).resolve()} restore --profile {profile}"


def backup_profile(profile: Path) -> Path:
    """Copy profile to its fixed backup path; refuse if a backup from an unfinished run is there."""
    bak = backup_path(profile)
    if bak.exists() or seal_path(profile).exists():
        raise ProfileError(
            f"{bak} exists: an earlier wrapper run did not restore the profile (killed?).\n"
            f"  The profile may still hold that run's Start Up changes. Quit the PanelPro it left, then\n"
            f"  {recovery_command(profile)}"
        )
    if not profile.is_file():
        raise ProfileError(f"profile.xml not found: {profile}")
    shutil.copy2(profile, bak)
    return bak


def seal_profile(profile: Path) -> Path:
    if not backup_path(profile).is_file():
        raise ProfileError(f"no backup for {profile}; seal comes after backup and patching")
    seal = seal_path(profile)
    seal.write_text(_sha(profile) + "\n", encoding="utf-8")
    return seal


def restore_profile(profile: Path, force: bool = False) -> str:
    """Put the backup back over profile and remove the backup and the seal."""
    bak, seal = backup_path(profile), seal_path(profile)
    if not bak.is_file():
        raise ProfileError(f"no backup to restore: {bak}")
    note = ""
    sealed = seal.read_text(encoding="utf-8").strip() if seal.is_file() else None
    current = _sha(profile) if profile.is_file() else None
    unexpected = current not in (sealed, _sha(bak))
    if not force:
        try:
            running = tables.jmri_running()
        except tables.JmriCheckError as exc:
            raise ProfileError(f"{exc}; not restored (restore --force skips this check)") from exc
        if running:
            raise ProfileError("PanelPro, DecoderPro or CATS is running; quit it, then restore")
        if sealed is None:
            raise ProfileError(
                f"{seal} is missing (the run stopped while patching): compare {profile} "
                f"with {bak} by hand, then restore with --force"
            )
        if unexpected:
            raise ProfileError(
                f"{profile} changed since the run patched it (not the sealed file); "
                f"compare it with {bak}, then restore with --force"
            )
    elif unexpected:
        note = f" (overwrote changes made to {profile} after the run patched it)"
    tmp = profile.with_name(profile.name + ".hart-run.tmp")
    shutil.copy2(bak, tmp)
    os.replace(tmp, profile)
    bak.unlink()
    seal.unlink(missing_ok=True)
    return f"restored {profile} from {bak}{note}"


# ------------------------------------------------------------------ .properties


def _logical_lines(text: str):
    natural = re.split(r"\r\n|\r|\n", text)
    i = 0
    while i < len(natural):
        line = natural[i].lstrip(" \t\f")
        i += 1
        if not line or line[0] in "#!":
            continue
        while (len(line) - len(line.rstrip("\\"))) % 2 == 1:
            line = line[:-1]
            if i >= len(natural):
                break
            line += natural[i].lstrip(" \t\f")
            i += 1
        yield line


_ESCAPES = {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}


def _unescape(chars: str, where: Path) -> str:
    out, i = [], 0
    while i < len(chars):
        c = chars[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= len(chars):
            break
        c = chars[i]
        if c == "u":
            code = chars[i + 1 : i + 5]
            if not re.fullmatch(r"[0-9a-fA-F]{4}", code):
                raise ProfileError(f"{where}: malformed \\u escape {chars[i - 1 : i + 5]!r}")
            out.append(chr(int(code, 16)))
            i += 5
            continue
        out.append(_ESCAPES.get(c, c))  # Java drops the backslash before any other character
        i += 1
    return "".join(out)


def read_properties(path: Path) -> dict[str, str]:
    """A Java .properties file, as java.util.Properties.load reads it."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in _logical_lines(path.read_text(encoding="utf-8", errors="strict")):
        i = 0
        while i < len(line) and line[i] not in "=: \t\f":
            i += 2 if line[i] == "\\" else 1
        key = line[:i]
        while i < len(line) and line[i] in " \t\f":
            i += 1
        if i < len(line) and line[i] in "=:":
            i += 1
            while i < len(line) and line[i] in " \t\f":
                i += 1
        out[_unescape(key, path)] = _unescape(line[i:], path)
    return out


# ------------------------------------------------------------------ profile checks


def _portable_dir(value: str, profile_dir: Path) -> Path | None:
    """JMRI portable path (home:, profile:, absolute) as a folder; None for other forms."""
    if value.startswith("home:"):
        return Path.home() / value[len("home:") :]
    if value.startswith("profile:"):
        return profile_dir / value[len("profile:") :]
    if value.startswith("/"):
        return Path(value)
    return None


def profile_user_files(profile_dir: Path) -> Path:
    """The user files folder JMRI uses for this profile, as FileLocationsPreferences decides it.

    The shared value wins when it is profile:...; otherwise a node value overrides it.
    """
    shared_file = profile_dir / "profile" / "profile.properties"
    shared = read_properties(shared_file).get(USER_FILES_KEY, "profile:")
    value = shared
    if not shared.startswith("profile:"):
        nodes = {}
        for p in sorted((profile_dir / "profile").glob("*/profile.properties")):
            v = read_properties(p).get(USER_FILES_KEY)
            if v:
                nodes[p] = v
        if len(set(nodes.values())) > 1:
            raise ProfileError(
                f"{profile_dir}: its node folders name different user files folders "
                f"({sorted(set(nodes.values()))}); make them agree"
            )
        if nodes:
            value = next(iter(nodes.values()))
    found = _portable_dir(value, profile_dir)
    if found is None:
        raise ProfileError(
            f"{profile_dir}: user files {value!r} is a form this cannot resolve "
            "(use home:, profile: or an absolute folder)"
        )
    return found


def _safe(what: str, value: str) -> None:
    if not SAFE_PATH.fullmatch(value):
        raise ProfileError(
            f"{what} {value!r} holds a space or a shell character; StartJMRI splits it. "
            "Use a path of letters, digits and . _ - / only"
        )


def _check_launch(profile: Path, launch: str, pid: str, live: bool) -> None:
    profile_dir = profile.parent.parent
    if launch.startswith("/"):
        target = Path(launch)
        if not target.is_dir() and Path(launch + ".jmri").is_dir():
            target = Path(launch + ".jmri")
        if target.resolve() != profile_dir.resolve():
            raise ProfileError(
                f"JMRI_PROFILE {launch} is not the profile of JMRI_PROFILE_XML {profile}: "
                "the run would patch one profile and start another"
            )
    elif not pid:
        raise ProfileError(
            f"{profile.parent / 'profile.properties'} has no profile.id to check JMRI_PROFILE {launch} against"
        )
    elif pid != launch:
        raise ProfileError(
            f"JMRI_PROFILE {launch} is not the profile of JMRI_PROFILE_XML {profile} (its id is {pid}): "
            "the run would patch one profile and start another"
        )
    elif not live and launch == LIVE_PROFILE_ID:
        raise ProfileError(
            f"{profile_dir} carries the live profile's id; JMRI could start the live profile. "
            "Leave JMRI_PROFILE unset so the run starts it by folder"
        )


def check_profile(profile: Path, launch: str, user_files: str | None) -> Path:
    """Check that JMRI started with -p launch reads profile; return the user files folder."""
    _safe("JMRI_PROFILE_XML", str(profile))
    _safe("JMRI_PROFILE", launch)
    if user_files:
        _safe("JMRI_USER_FILES", user_files)
    if profile.name != "profile.xml" or profile.parent.name != "profile":
        raise ProfileError(f"not a JMRI profile.xml (want <name>.jmri/profile/profile.xml): {profile}")
    profile_dir = profile.parent.parent
    live = profile_dir.resolve() == live_profile_dir().resolve()
    pid = read_properties(profile.parent / "profile.properties").get("profile.id", "")
    _check_launch(profile, launch, pid, live)
    found = profile_user_files(profile_dir)
    if not live and found.resolve() == live_user_files().resolve():
        raise ProfileError(
            f"{profile_dir} uses the live user files folder {found}. For a rehearsal set "
            f"{USER_FILES_KEY}=<scratch folder>/ in its profile/profile.properties (and any node "
            "folder's), then run again"
        )
    if user_files and Path(user_files).resolve() != found.resolve():
        raise ProfileError(f"JMRI_USER_FILES {user_files} is not the user files folder of {profile_dir} ({found})")
    return found


JMRI_UNKNOWN = 2  # jmri-running's exit when the check cannot say (pgrep missing or failing)


def _dispatch(ap: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Run one profile action; a refusal raises ProfileError."""
    if args.action == "checkout-scripts":
        if not (args.tables and args.out):
            ap.error("checkout-scripts requires --tables and --out")
        print("\n".join(checkout_scripts(args.tables, args.out)))
        return
    if args.profile is None:
        ap.error(f"{args.action} requires --profile")
    if args.action == "check-profile":
        if not args.launch:
            ap.error("check-profile requires --launch")
        print(check_profile(args.profile, args.launch, args.user_files))
    elif args.action == "quiet-startup":
        if not args.run:
            ap.error("quiet-startup requires --run")
        try:
            print("\n".join(quiet_startup(args.profile, args.run)))
        except jmri_profile.StartupPatchError as exc:  # one line, as the profile checks above
            raise ProfileError(f"{args.profile}: {exc}") from exc
    elif args.action == "backup":
        print(backup_profile(args.profile))
    elif args.action == "mqtt-brokers":
        print("\n".join(mqtt_brokers(args.profile)))
    elif args.action == "seal":
        print(seal_profile(args.profile))
    else:
        print(restore_profile(args.profile, args.force))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = (
        "check-profile",
        "quiet-startup",
        "backup",
        "seal",
        "restore",
        "jmri-running",
        "mqtt-brokers",
        "checkout-scripts",
    )
    ap.add_argument("action", choices=actions)
    ap.add_argument("--profile", type=Path)
    ap.add_argument("--launch", help="check-profile: the JMRI -p value (profile id or folder)")
    ap.add_argument("--user-files", help="check-profile: the user files folder the run expects")
    ap.add_argument("--run", help="quiet-startup: the wrapper's own script, added enabled")
    ap.add_argument("--tables", type=Path, help="checkout-scripts: the tables.xml to copy")
    ap.add_argument("--out", type=Path, help="checkout-scripts: the copy to write")
    ap.add_argument("--force", action="store_true", help="restore: skip the running and changed checks")
    args = ap.parse_args()
    if args.action == "jmri-running":
        state = tables.jmri_state()
        if state is tables.JmriState.UNKNOWN:
            print("unknown", file=sys.stderr)
        sys.exit({tables.JmriState.RUNNING: 0, tables.JmriState.STOPPED: 1}.get(state, JMRI_UNKNOWN))
    try:
        _dispatch(ap, args)
    except ProfileError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
