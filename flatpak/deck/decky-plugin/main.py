"""Backend of the Luch plugin: talks to luchd (session bus, dev.luch.Luch1) with busctl.

Decky runs plugins as the user, but the session bus address is not always in the environment,
so it is built from the user's runtime directory.
"""
import asyncio
import glob
import hashlib
import json
import os
import pwd
import re
import shutil
import ssl
import stat
import subprocess
import tempfile
import time

import aiohttp
import decky

BUS = "dev.luch.Luch1"
PATH = "/dev/luch/Luch1"
IFACE = "dev.luch.Luch1"

SIZES = ["1280x720", "1920x1080", "2560x1440", "3840x2160"]
SETTINGS = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")


USER = decky.DECKY_USER or "deck"
UID = pwd.getpwnam(USER).pw_uid
RUNTIME = f"/run/user/{UID}"
SOCKET = f"{RUNTIME}/luch/kms.sock"
# The fast-mode helper runs as root, so it is root's own copy, outside the home folder: luch-deck-root.sh puts it there
# from a release root downloaded and checked itself. Never the user's Flatpak (issue #26): any program of the user's may
# change that. An older Luch kept a copy in this plugin's folder: it is only looked for to stop it.
STORE = "/var/lib/luch"
HELPER = os.path.join(STORE, "helper", "luch-kms")
HELPER_DIR = os.path.join(decky.DECKY_PLUGIN_DIR, "helper")
TRUSTED_UIDS = (0,)

_helper = None
_dimmer_task = None
_asker_task = None
_question = {}   # luchd's open question whether a device may control this Deck
_refreshing = False

# The self-heal luch-setup sets up (root's, deckyheal/): its timer runs it at boot and every 15 minutes, and it brings
# this plugin and the helper along when the Flatpak changes. HEAL_CONF says luch-setup set this Deck up.
ROOT_SCRIPT = os.path.join(STORE, "luch-deck-root.sh")
HEAL_CONF = "/etc/luch/heal.conf"
HEAL_TIMER = "/etc/systemd/system/luch-deckyheal.timer"
HEAL_SERVICE = "/etc/systemd/system/luch-deckyheal.service"
HEAL_EVERY = 900            # at most one heal started from here per 15 minutes
_healed_at = 0.0
_user_commit_cache = (0.0, "")

# Luch itself (luchd, luch-kms) is a Flatpak. A plugin from the Decky store brings only this panel, so the panel can fetch
# and set up the rest itself, from the same release the installer on the Luch site uses (GitHub first, ALS after it).
APP_ID = "toxblh.luch.Luch"
DOWNLOADS = "/var/tmp"
DOWNLOAD_MAX = 256 << 20     # luch.flatpak is a few MB; a source that sends more is not taken
RELEASES = [
    "https://github.com/Luch-stream/luch-linux/releases/download/deck-latest",
    "https://altlinux.space/Luch/luch-linux/releases/download/deck-latest",
]
HOME = pwd.getpwnam(USER).pw_dir
UNIT_FILE = os.path.join(HOME, ".config/systemd/user/luchd-flatpak.service")
UNIT = """[Unit]
Description=Luch sender daemon (Flatpak)

[Service]
ExecStartPre=-/usr/bin/pkill -x luchd
ExecStart=/usr/bin/flatpak run toxblh.luch.Luch
ExecStop=-/usr/bin/pkill -x luchd
Restart=on-failure

[Install]
WantedBy=default.target
"""
INSTALL_STAGES = 4
_inst = {"running": False, "done": False, "stage": 0, "text": "", "error": ""}

# The built-in screen goes off this long after the last Steam menu closed, while a mirror runs.
DIM_AFTER = 4.0
CEF = "http://127.0.0.1:8080"
MENU_WINDOWS = ("QuickAccess", "MainMenu")   # the "···" panel and the Steam button menu


def _backlight():
    dirs = sorted(glob.glob("/sys/class/backlight/*/"))
    return dirs[0] if dirs else None


def _dim(dark: bool):
    """Brightness to the minimum, or back to what it was. The display output stays active, so the picture is still
    captured. The old brightness is kept on disk: a crash must not leave the screen dark (_main puts it back)."""
    bl = _backlight()
    if not bl:
        return
    data = _load()
    try:
        if dark and "saved_brightness" not in data:
            with open(bl + "brightness") as f:
                data["saved_brightness"] = int(f.read())
            _save(data)
            with open(bl + "brightness", "w") as f:
                f.write("0")
        elif not dark:
            if _read(bl + "bl_power") != "0":   # an earlier version switched the backlight power off
                with open(bl + "bl_power", "w") as f:
                    f.write("0")
            if "saved_brightness" in data:
                with open(bl + "brightness", "w") as f:
                    f.write(str(data.pop("saved_brightness")))
                _save(data)
    except OSError as e:
        decky.logger.error(f"backlight: {e}")


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def _sys_env():
    """Decky is a PyInstaller bundle: it points LD_LIBRARY_PATH at its own unpacked libraries (/tmp/_MEI…, with an
    older libssl). System tools such as flatpak must load the system libraries instead, or they fail with
    "OPENSSL_3.5.0 not found"."""
    env = dict(os.environ)
    orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
    if orig is not None:
        env["LD_LIBRARY_PATH"] = orig
    else:
        env.pop("LD_LIBRARY_PATH", None)
    for k in ("LD_PRELOAD", "PYTHONHOME", "PYTHONPATH", "SSL_CERT_FILE", "SSL_CERT_DIR"):
        env.pop(k, None)
    return env


def _as_user(*args, timeout=60, input=None):
    cmd = ["runuser", "-u", USER, "--", "env", f"XDG_RUNTIME_DIR={RUNTIME}",
           f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUNTIME}/bus", *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_sys_env(), input=input)


VKCAP = ".local/share/flatpak/app/" + APP_ID + "/current/active/files/share/luch/vkcap"
VKCAP_MANIFEST = "luch_vkcap.x86_64.json"


def _vkcap_there():
    return os.path.isfile(os.path.join(HOME, VKCAP, "libluch_vkcap.so"))


def _vkcap_register():
    """Tells the Vulkan loader of the layer that takes a game's frames from the game itself: its manifest in the user's
    folder, naming the Flatpak's library by its whole path. It loads only into a game started with LUCH_VKCAPTURE=1.
    Read and written as the user, whose folders both are: root follows no path there."""
    if not _vkcap_there():
        return
    r = _as_user("sh", "-c", 'set -e; mkdir -p "$2"; '
                 'sed "s|\\"libluch_vkcap.so\\"|\\"$1/libluch_vkcap.so\\"|" "$1/$3" > "$2/$3.new"; mv "$2/$3.new" "$2/$3"',
                 "sh", os.path.join(HOME, VKCAP), os.path.join(HOME, ".local/share/vulkan/implicit_layer.d"), VKCAP_MANIFEST)
    if r.returncode != 0:
        decky.logger.error(f"the games' layer: {r.stderr.strip()}")


def _installed():
    return os.path.isdir(os.path.join(HOME, ".local/share/flatpak/app", APP_ID))


def _trusted(path):
    """Whether root may run or load `path`: it and every folder above it are root's, none is a link, and no one else
    can write any of them."""
    path = os.path.abspath(path)
    parts = path.split(os.sep)[1:]
    cur = os.sep
    for part in [""] + parts:
        cur = os.path.join(cur, part) if part else cur
        try:
            st = os.lstat(cur)
        except OSError:
            return False
        if stat.S_ISLNK(st.st_mode) or st.st_uid not in TRUSTED_UIDS or st.st_mode & 0o022:
            return False
    return stat.S_ISREG(st.st_mode)


def _sha256(path):
    """The SHA-256 of a plain file, read without following a link."""
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(f"{path} is not a plain file")
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest():
    """{"helper/luch-kms": sha256, ...}: what luch-deck-root.sh install recorded in root's store for its copy of the
    release (sha256sum's lines, paths relative to the store). Empty when there is none or it is not root's alone."""
    path = os.path.join(os.path.dirname(os.path.dirname(HELPER)), "manifest")
    if not _trusted(path):
        return {}
    out = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f.read(1 << 20).splitlines():
            m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            if m:
                out[m.group(2)] = m.group(1)
    return out


def _helper_ok():
    """Root's helper and every library next to it are root's own, and each is the file the checked release brought:
    every file in the folder is listed in root's manifest with its SHA-256, and every file listed for it is there
    (LD_LIBRARY_PATH points at the folder: whatever is in it may be loaded)."""
    folder = os.path.dirname(HELPER)
    if not _trusted(HELPER):
        return False
    try:
        names = os.listdir(folder)
        if not all(_trusted(os.path.join(folder, f)) for f in names):
            return False
        want = {k: v for k, v in _manifest().items() if k.startswith("helper/")}
        have = {"helper/" + f: _sha256(os.path.join(folder, f)) for f in names}
    except OSError:
        return False
    return bool(want) and have == want


def _ensure_helper():
    """Whether root's helper is there. Nothing is copied from the user's Flatpak: when it is missing (a plugin from the
    store, or a Deck set up by an older Luch), _refresh_root fetches the release."""
    return _helper_ok()


def _helper_env():
    """The helper runs as root and loads Mesa (EGL), which reads its settings and shader cache from HOME and XDG_*:
    root's own, never the user's, and no shader cache at all. Its libraries come from root's folder only."""
    env = {k: v for k, v in _sys_env().items() if not k.startswith("XDG_")}
    env.update(HOME="/root", MESA_SHADER_CACHE_DISABLE="true", LD_LIBRARY_PATH=os.path.dirname(HELPER))
    return env


def _start_helper():
    global _helper
    if _helper and _helper.poll() is None:
        return
    if _helper_ok():
        _helper = subprocess.Popen([HELPER, "--serve", SOCKET, "--uid", str(UID)], env=_helper_env())
        decky.logger.info(f"Luch helper started (pid {_helper.pid})")
    elif os.path.exists(HELPER):
        decky.logger.error(f"{HELPER} is not root's alone, or not what root's manifest says (none yet: a store "
                           "made before manifests): not started, fast mode off until the release is taken again")
    else:
        decky.logger.info("Luch helper not found: fast mode off")


def _root_only(path):
    """Whether only root can change the plain file `path`: it is root's, no one else can write it, it is no link, and
    every folder above it is root's and either closed to others' writes or sticky (/var/tmp: no one else can move or
    replace root's folder in it)."""
    path = os.path.abspath(path)
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_uid not in TRUSTED_UIDS or st.st_mode & 0o022:
        return False
    cur = os.path.dirname(path)
    while True:
        try:
            st = os.lstat(cur)
        except OSError:
            return False
        if not stat.S_ISDIR(st.st_mode) or st.st_uid not in TRUSTED_UIDS or (
                st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX):
            return False
        if cur == os.sep:
            return True
        cur = os.path.dirname(cur)


def _writes_manifest(script):
    """Whether a release's luch-deck-root.sh records root's copy in a manifest (one made before that would leave a
    copy the helper's check refuses)."""
    try:
        with open(script, "rb") as f:
            return re.search(rb"(?m)^verify_store\(\)", f.read(1 << 20)) is not None
    except OSError:
        return False


def _install_root(bundle, sha):
    """The helper (and, through luch-deck-root.sh, the plugin and the self-heal scripts) from a luch.flatpak root
    downloaded and checked: unpacked into a Flatpak installation of root's own, in a folder only root can open. The
    file is checked again right before: still root's alone, and still the SHA-256 the release published."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise RuntimeError(f"not a SHA-256: {sha!r}")
    if not _root_only(bundle):
        raise RuntimeError(f"{bundle} is not root's alone: not unpacked")
    if _sha256(bundle) != sha:
        raise RuntimeError(f"{bundle} is not the release that was checked: not unpacked")
    work = tempfile.mkdtemp(prefix="luch-root-", dir="/tmp")    # not TMPDIR: install refuses a folder not root's
    try:
        env = dict(_sys_env(), FLATPAK_USER_DIR=os.path.join(work, "fp"))
        r = subprocess.run(["flatpak", "install", "--user", "--no-deps", "--noninteractive", "-y", bundle],
                           env=env, capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError("unpack: " + (r.stderr or r.stdout).strip()[-200:])
        commit = subprocess.run(["flatpak", "info", "--user", "-c", APP_ID], env=env, capture_output=True, text=True,
                                timeout=60).stdout.strip()
        share = os.path.join(work, "fp/app", APP_ID, "current/active/files/share/luch")
        if not _writes_manifest(os.path.join(share, "deckyheal/luch-deck-root.sh")):
            raise RuntimeError(f"the release {commit} writes no manifest of root's copy: not installed")
        r = subprocess.run(["bash", os.path.join(share, "deckyheal/luch-deck-root.sh"), "install", share, sha, commit],
                           env=_sys_env(), capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError("helper: " + r.stderr.strip()[-200:])
        decky.logger.info(f"Luch helper installed from the release {commit}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


async def _refresh_root():
    """Root's helper is missing: the release, downloaded and checked here, brings it."""
    global _refreshing
    if _refreshing:
        return
    _refreshing = True
    try:
        path, sha = await _download()
        try:
            await asyncio.to_thread(_install_root, path, sha)
        finally:
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        _start_helper()
    except Exception as e:
        decky.logger.error(f"helper: {e}")
    finally:
        _refreshing = False


def _root_release():
    """{"commit": ..., "seen": ...}: the release root installed last (luch-deck-root.sh's release file), and the build of
    the user's Flatpak it saw and left alone (not the published release: a developer's). Empty when not root's alone."""
    path = os.path.join(STORE, "release")
    out = {}
    if not _trusted(path):
        return out
    with open(path, encoding="ascii", errors="replace") as f:
        for line in f.read(65536).splitlines():
            k, _, v = line.partition("=")
            if k in ("commit", "seen") and re.fullmatch(r"[0-9a-f]{64}", v):
                out[k] = v
    return out


def _user_commit():
    """The commit of the user's Flatpak (only compared with root's: nothing is taken from it), asked at most every 30 s."""
    global _user_commit_cache
    at, commit = _user_commit_cache
    if time.monotonic() - at < 30:
        return commit
    try:
        r = _as_user("flatpak", "info", "--user", "-c", APP_ID, timeout=20)
        commit = r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        commit = ""
    if not re.fullmatch(r"[0-9a-f]{64}", commit):
        commit = ""
    _user_commit_cache = (time.monotonic(), commit)
    return commit


def _decky_old():
    """Whether this plugin and the fast-mode helper are older than the Luch Flatpak (an update of the Flatpak alone:
    luchd then asks the helper for what it cannot do, and the fast mode does not start). "" when they are the same
    release (or the Flatpak is a build root saw and left alone); "updating" when the self-heal is there to bring them
    along (at its next run, or now: _kick_heal); "reinstall" when only the Install Luch shortcut can (no self-heal)."""
    if not _installed():
        return ""
    user = _user_commit()
    if not user:
        return ""
    rel = _root_release()
    if user in (rel.get("commit"), rel.get("seen")):
        return ""
    return "updating" if os.path.isfile(HEAL_SERVICE) and _trusted(ROOT_SCRIPT) else "reinstall"


def _heal_check():
    """The self-heal's timer gone on a Deck luch-setup set up (seen: the service and its timers.target.wants link left,
    no heal for days): root's script puts it back from root's store. Then, when the Flatpak is newer than this plugin,
    the heal is started now instead of at its next run. Never during a show (the heal restarts Decky Loader)."""
    if os.path.isfile(HEAL_CONF) and not os.path.isfile(HEAL_TIMER) and _trusted(ROOT_SCRIPT):
        r = subprocess.run(["bash", ROOT_SCRIPT, "units"], env=_sys_env(), capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            decky.logger.info("the self-heal's timer was missing: put back")
        else:
            decky.logger.error("the self-heal's timer is missing and was not put back: " + r.stderr.strip()[-200:])
    if _decky_old() == "updating":
        _kick_heal()


def _kick_heal():
    """Starts the self-heal now (it takes the release, puts this plugin and the helper in, restarts Decky Loader): at
    most once per HEAL_EVERY, and not while a show runs (the heal postpones then anyway)."""
    global _healed_at
    if time.monotonic() - _healed_at < HEAL_EVERY and _healed_at:
        return False
    try:
        if _mirroring():
            return False
    except Exception:
        pass
    _healed_at = time.monotonic()
    r = subprocess.run(["systemctl", "start", "--no-block", "luch-deckyheal.service"], env=_sys_env(),
                       capture_output=True, text=True, timeout=30)
    decky.logger.info("the Flatpak is newer than the Decky part: the self-heal started" if r.returncode == 0
                      else "the self-heal did not start: " + r.stderr.strip()[-200:])
    return r.returncode == 0


def _ssl_context():
    """Decky's own Python has no CA bundle of its own: use the system's (SteamOS keeps it under /etc/ssl)."""
    for path in ("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/cert.pem", "/etc/pki/tls/certs/ca-bundle.crt"):
        if os.path.isfile(path):
            return ssl.create_default_context(cafile=path)
    return None


async def _download():
    """luch.flatpak from the first source that gives a file with the right hash; returns its path and the hash. The
    folder is root's: the user can read the file (to install it), not change it."""
    work = tempfile.mkdtemp(prefix="luch-install-", dir=DOWNLOADS)
    os.chmod(work, 0o755)
    try:
        return await _download_into(work)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


async def _download_into(work):
    """The SHA-256 the first source that answers publishes (GitHub; ALS only when GitHub cannot be reached), then only
    the luch.flatpak with that SHA-256, from whichever source has it: a source behind the other is never taken."""
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=_ssl_context())) as http:
        want = None
        for base in RELEASES:
            try:
                async with http.get(f"{base}/luch.flatpak.sha256", timeout=aiohttp.ClientTimeout(total=20)) as r:
                    r.raise_for_status()
                    # a few bytes are all a SHA-256 needs: no more of the answer is read, whatever its size
                    w = ((await r.content.read(4096)).decode("ascii", "replace").split() or [""])[0]
                if re.fullmatch(r"[0-9a-f]{64}", w):
                    want = w
                    break
                decky.logger.warning(f"{base}: no SHA-256 published")
            except Exception as e:
                decky.logger.warning(f"{base}: {e}")
        if want is None:
            raise RuntimeError("no source publishes a SHA-256")
        for base in RELEASES:
            try:
                path = os.path.join(work, "luch.flatpak")
                h = hashlib.sha256()
                async with http.get(f"{base}/luch.flatpak", timeout=aiohttp.ClientTimeout(total=300)) as r:
                    r.raise_for_status()
                    total, got = int(r.headers.get("Content-Length", 0)), 0
                    with open(path, "wb") as f:
                        async for chunk in r.content.iter_chunked(1 << 16):
                            f.write(chunk)
                            h.update(chunk)
                            got += len(chunk)
                            if got > DOWNLOAD_MAX:
                                raise RuntimeError("luch.flatpak is larger than any release")
                            _inst["text"] = f"{got * 100 // total} %" if total else ""
                if h.hexdigest() == want:
                    os.chmod(path, 0o644)
                    return path, want
                decky.logger.warning(f"{base}: luch.flatpak is not the published release")
            except Exception as e:
                decky.logger.warning(f"{base}: {e}")
    raise RuntimeError("download")


def _clean_downloads():
    """What a download that stopped (Decky restarted half-way) left in /var/tmp: root's own folders only. /var/tmp is
    open to all, so a link or someone else's folder of that name is left alone."""
    try:
        names = os.listdir(DOWNLOADS)
    except OSError:
        return
    for name in names:
        if not name.startswith("luch-install-"):
            continue
        try:
            st = os.lstat(os.path.join(DOWNLOADS, name))
            if stat.S_ISDIR(st.st_mode) and st.st_uid in TRUSTED_UIDS:
                shutil.rmtree(os.path.join(DOWNLOADS, name))   # the fd-based walk: no link in it is followed
        except OSError:
            pass


def _flatpak_install(path):
    r = _as_user("flatpak", "install", "--user", "--noninteractive", "-y", "--or-update", path, timeout=1200)
    if r.returncode != 0:
        raise RuntimeError("flatpak: " + (r.stderr or r.stdout).strip().splitlines()[-1][:200])


def _enable_service():
    # Written by the user: root writing or changing owners in the home folder would follow a link the user put there.
    r = _as_user("sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", UNIT_FILE, input=UNIT)
    if r.returncode != 0:
        raise RuntimeError("service: " + r.stderr.strip()[:200])
    _as_user("systemctl", "--user", "daemon-reload")
    r = _as_user("systemctl", "--user", "enable", "--now", "luchd-flatpak.service")
    if r.returncode != 0:
        raise RuntimeError("service: " + r.stderr.strip()[:200])
    # SteamOS ships Avahi with publishing off, and luchd then cannot announce this Deck as a sender.
    conf = "/etc/avahi/avahi-daemon.conf"
    try:
        text = open(conf).read()
        fixed = text.replace("disable-publishing=yes", "disable-publishing=no").replace(
            "disable-user-service-publishing=yes", "disable-user-service-publishing=no")
        if fixed != text:
            open(conf, "w").write(fixed)
            subprocess.run(["systemctl", "restart", "avahi-daemon"], timeout=30, env=_sys_env())
            _as_user("systemctl", "--user", "restart", "luchd-flatpak.service")
    except OSError as e:
        decky.logger.warning(f"avahi: {e}")


async def _run_install():
    _inst.update(running=True, done=False, stage=1, text="", error="")
    try:
        path, sha = await _download()
        _inst.update(stage=2, text="")
        try:
            await asyncio.to_thread(_flatpak_install, path)
            # The helper root runs comes from the same checked file, not from the user's installation of it. Without
            # it Luch still works, without the fast mode.
            try:
                await asyncio.to_thread(_install_root, path, sha)
            except Exception as e:
                decky.logger.error(f"helper: {e}")
        finally:
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        _inst.update(stage=3)
        await asyncio.to_thread(_enable_service)
        _kill_stale_helpers()
        _start_helper()
        _inst.update(stage=4)
        for _ in range(30):
            try:
                await asyncio.to_thread(_call, "Receivers")
                break
            except Exception:
                await asyncio.sleep(1)
        else:
            raise RuntimeError("luchd does not answer")
        _inst.update(done=True)
        # The plugin in Decky is the self-heal's to replace (it restarts Decky Loader): it takes the release just
        # installed for root and puts this panel and the helper in at once, when luch-setup set it up.
        if os.path.isfile(HEAL_SERVICE):
            await asyncio.to_thread(_kick_heal)
    except Exception as e:
        decky.logger.error(f"install: {e}")
        _inst["error"] = str(e)
    finally:
        _inst["running"] = False


def _kill_stale_helpers():
    """Decky restarts leave the previous run's helper alive (KillMode=process): one helper is enough.
    Returns how many were stopped: the streams they carried are gone with them."""
    n = 0
    exes = (HELPER, os.path.join(HELPER_DIR, "luch-kms"))   # root's, and an older Luch's in the plugin folder
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
            if argv[0].decode() in exes and b"--serve" in argv:
                os.kill(int(pid), 15)
                n += 1
        except (OSError, ValueError):
            pass
    return n


def _stop_all():
    """End every running session, so the panel does not claim a mirror that no longer exists."""
    try:
        for row in _call("Receivers")["data"][0]:
            if row[7]:
                _call("StopMirror", "s", row[0])
    except Exception as e:
        decky.logger.info(f"stop sessions: {e}")


def _mirroring():
    return any(r[7] for r in _call("Receivers")["data"][0])


async def _menu_open(http):
    """Is the Steam button menu or the Quick Access panel on screen? Unknown counts as yes (screen stays on)."""
    try:
        async with http.get(f"{CEF}/json", timeout=aiohttp.ClientTimeout(total=2)) as r:
            tabs = await r.json()
        for t in tabs:
            if t.get("title", "").startswith(MENU_WINDOWS):
                async with http.ws_connect(t["webSocketDebuggerUrl"], timeout=2) as ws:
                    await ws.send_json({"id": 1, "method": "Runtime.evaluate",
                                        "params": {"expression": "document.visibilityState", "returnByValue": True}})
                    msg = await asyncio.wait_for(ws.receive_json(), 2)
                    if msg["result"]["result"]["value"] != "hidden":
                        return True
        return False
    except Exception:
        return True


async def _dim_loop():
    quiet = None
    mirroring, checked = False, 0.0
    async with aiohttp.ClientSession() as http:
        while True:
            enabled = _load().get("dim_screen", False)
            now = time.monotonic()
            try:
                if enabled and now - checked >= 1.5:   # busctl is the slow part, the menus are polled faster
                    mirroring, checked = await asyncio.to_thread(_mirroring), now
                if enabled and mirroring and not await _menu_open(http):
                    quiet = quiet or now
                    if now - quiet >= DIM_AFTER:
                        _dim(True)
                else:
                    quiet = None
                    _dim(False)
            except Exception as e:
                quiet, mirroring = None, False
                _dim(False)
                decky.logger.error(f"dimmer: {e}")
            await asyncio.sleep(0.4 if enabled and mirroring else 2 if not enabled else 1)


def _busctl(*args, timeout=20):
    # The plugin runs as root (it starts the grabber); luchd lives on the user's session bus.
    cmd = ["runuser", "-u", USER, "--", "env", f"XDG_RUNTIME_DIR={RUNTIME}",
           f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUNTIME}/bus", "busctl", "--user", "--json=short", *args]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_sys_env())
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "busctl failed")
    return json.loads(out.stdout) if out.stdout.strip() else {}


def _call(method, signature="", *values, timeout=20):
    return _busctl(f"--timeout={timeout}", "call", BUS, PATH, IFACE, method,
                   *([signature, *map(str, values)] if signature else []), timeout=timeout + 5)


def code_rule(state):
    """What the code field takes for luchd's pairing state (its Pairing method): {min, max, hint, password}. A Luch
    receiver's code is six digits, a Miracast sink's PIN eight; an AirPlay TV's as long as the TV makes it
    (`min_digits`..`max_digits`, 4 to 8: an LG shows 4), `hint_digits` where luchd knows it; "password" any text.
    As GNOME's code.js and luch-parity's spec/pair_codes.json."""
    state = state if isinstance(state, dict) else {}
    if state.get("step") == "password":
        return {"min": 1, "max": 1024, "hint": None, "password": True}
    lo, hi = state.get("min_digits"), state.get("max_digits")
    if isinstance(lo, int) and isinstance(hi, int) and not isinstance(lo, bool) and 1 <= lo <= hi:
        hint = state.get("hint_digits")
        return {"min": lo, "max": hi, "hint": hint if isinstance(hint, int) else None, "password": False}
    n = state.get("digits")
    n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 6
    return {"min": n, "max": n, "hint": n, "password": False}


def clean_code(typed):
    """The digits of a typed code, spaces, dashes, tabs and line ends between them dropped; None when anything else
    is in it (luchd checks the length against the device)."""
    digits = "".join(ch for ch in str(typed or "") if ch not in " -\t\r\n")
    return digits if digits and all("0" <= ch <= "9" for ch in digits) else None


def _pairing_state(rid):
    """luchd's pairing state of `rid` (its Pairing method), {} when it cannot say (an older luchd)."""
    try:
        state = json.loads(_call("Pairing", "s", rid)["data"][0])
        return state if isinstance(state, dict) else {}
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError):
        return {}


def _gdbus(method, *values, timeout=20):
    """A call whose refusal must reach the person in words: busctl prints only the error's name ("Access denied"),
    gdbus its message, where luchd says why (the TV asks for pairing, or ignores this Deck after wrong codes)."""
    args = [json.dumps(v) if isinstance(v, str) else str(v) for v in values]
    cmd = ["runuser", "-u", USER, "--", "env", f"XDG_RUNTIME_DIR={RUNTIME}",
           f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUNTIME}/bus", "gdbus", "call", "--session", "--timeout", str(timeout),
           "--dest", BUS, "--object-path", PATH, "--method", f"{IFACE}.{method}", *args]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5, env=_sys_env())
    if out.returncode != 0:
        msg = re.sub(r"^(Error: )?GDBus\.Error:[\w.]+: ", "", out.stderr.strip())
        raise RuntimeError(msg or "gdbus failed")
    return out.stdout


def _devices():
    """luchd's Devices by their row's id; {} from an older luchd."""
    try:
        return {r["id"]: r for r in json.loads(_call("Devices")["data"][0])}
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError):
        return {}


def _ways(devices=None):
    """Every device's ways to show the screen, by its row's id: [{"kind", "id"}], luchd's own order, best first."""
    rows = _devices() if devices is None else devices
    try:
        return {rid: [{"kind": t["kind"], "id": t["id"]} for t in r.get("transports", [])
                      if "mirror" in t.get("can", [])] for rid, r in rows.items()}
    except (KeyError, TypeError):  # its best way
        return {}


async def _next_question(seen):
    """luchd's open question whether a device may control this Deck, as soon as it is another than `seen` (0: none);
    {} when there is none. luchd holds the call for up to 50 s, so nothing is polled."""
    cmd = ["runuser", "-u", USER, "--", "env", f"XDG_RUNTIME_DIR={RUNTIME}",
           f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUNTIME}/bus", "busctl", "--user", "--json=short", "--timeout=60",
           "call", BUS, PATH, IFACE, "InputQuestion", "u", str(seen)]
    p = await asyncio.create_subprocess_exec(*cmd, env=_sys_env(), stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await p.communicate()
    finally:
        if p.returncode is None:   # the plugin is being unloaded
            p.terminate()
    if p.returncode != 0:
        raise RuntimeError(err.decode(errors="replace").strip() or "busctl failed")
    return json.loads(json.loads(out)["data"][0])


async def _ask_loop():
    """Game Mode shows no notifications: luchd's question comes to the panel, which asks it in a window of its own."""
    global _question
    while True:
        wait = 0
        try:
            q = await _next_question(_question.get("question", 0))
        except (RuntimeError, ValueError, KeyError, IndexError, TypeError, OSError):
            q, wait = {}, 10   # luchd is not up, or older than the question
        if q != _question:
            _question = q
            await decky.emit("input_question", q)
        await asyncio.sleep(wait)


def _target(rid):
    """What luchd is asked to show on: the way chosen for this device, else the device (luchd takes its best way).
    A chosen way that is not there now (the Luch app closed on the TV) leaves it to luchd too."""
    way = _load().get(rid, {}).get("way", "auto")
    if way == "auto":
        return rid
    return next((w["id"] for w in _ways().get(rid, []) if w["kind"] == way), rid)


def _codec(rid, choice):
    """The codec luchd remembers for a receiver; this plugin's own copy when luchd cannot say."""
    try:
        return _call("GetCodec", "s", rid)["data"][0]
    except RuntimeError:
        return choice.get("codec", "auto")


_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
SETTINGS_MAX = 1 << 20


def _settings_dir(create=False):
    """Decky's settings folder of this plugin, opened. It is in the user's home, which any program of the user's may
    change: the home folder is reached through root's own folders, and each step under it is opened without following
    a link (a link the user put anywhere on the way is refused, not followed)."""
    path = os.path.abspath(os.path.dirname(SETTINGS))
    home = os.path.realpath(HOME)
    rel = os.path.relpath(path, home)
    if rel == os.pardir or rel.startswith(os.pardir + os.sep):
        base, rel = "/", path.lstrip("/")          # not under the home folder: every step without a link
    else:
        base = home
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for part in [p for p in rel.split(os.sep) if p not in ("", os.curdir)]:
            try:
                nfd = os.open(part, _DIR, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, 0o755, dir_fd=fd)
                nfd = os.open(part, _DIR, dir_fd=fd)
            os.close(fd)
            fd = nfd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _load():
    try:
        fd = _settings_dir()
        try:
            # O_NONBLOCK: a FIFO put there opens at once and is refused as no plain file, instead of hanging root
            f = os.open(os.path.basename(SETTINGS), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                        dir_fd=fd)
        finally:
            os.close(fd)
        with os.fdopen(f, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return {}
            return json.loads(fh.read(SETTINGS_MAX))
    except (OSError, ValueError):
        return {}


def _save(data):
    """Written as root into Decky's settings folder, in the user's home: reached without following a link, written as
    a new file and renamed over the old one in that folder. A link or someone else's file there is replaced, never
    written through or cut short."""
    fd = _settings_dir(create=True)
    name = os.path.basename(SETTINGS)
    tmp = f".{name}.{os.getpid()}.new"
    try:
        try:
            os.unlink(tmp, dir_fd=fd)
        except FileNotFoundError:
            pass
        f = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=fd)
        with os.fdopen(f, "w") as out:
            json.dump(data, out)
        os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        os.close(fd)


# When the panel last asked for its state.
_asked = float("-inf")


class Plugin:
    async def state(self):
        """Everything the panel shows: receivers, sources, the saved choice per receiver, LocalAudio."""
        # The open panel asks every 2 s: a longer silence before means it has just opened. luchd looks for TVs by
        # itself only while a list is open.
        global _asked
        opened, _asked = time.monotonic() - _asked > 10, time.monotonic()
        try:
            if opened:
                _call("Refresh")
            rows = _call("Receivers")["data"][0]
        except Exception as e:  # luchd not running, or no busctl
            return {"up": False, "error": str(e), "receivers": [], "installed": _installed(), "install": dict(_inst)}
        saved = _load()
        try:
            sources = _call("Sources")["data"][0]
        except Exception:
            sources = ["fast"]
        # This panel lives in Game Mode, where gamescope draws the screen and there is no screen-sharing portal: only
        # the fast modes (the plane the Deck shows) work there. The portal ones are for Desktop Mode (the tray widget).
        sources = [v for v in sources if v.startswith("fast")] or ["fast"]
        try:
            local_audio = _busctl("get-property", BUS, PATH, IFACE, "LocalAudio")["data"]
        except Exception:
            local_audio = True
        devices = _devices()
        ways = _ways(devices)
        receivers = []
        for rid, name, model, addr, _iface, _port, connected, mirroring in rows:
            choice = saved.get(rid, {})
            receivers.append({
                "id": rid, "name": name, "model": model, "address": addr,
                "connected": connected, "mirroring": mirroring,
                "source": choice["source"] if choice.get("source") in sources else sources[0],
                "size": choice.get("size", "1920x1080"),
                "codec": _codec(rid, choice),
                "ways": list(dict.fromkeys(w["kind"] for w in ways.get(rid, []))),
                "way": choice.get("way", "auto"),
                # "ask" or "always": may it control this Deck; None where it cannot (another way than Luch's)
                "input": devices.get(rid, {}).get("input"),
            })
        try:
            old = await asyncio.to_thread(_decky_old)
        except Exception:
            old = ""
        return {"up": True, "receivers": receivers, "sources": sources, "sizes": SIZES, "local_audio": local_audio,
                "dim_screen": saved.get("dim_screen", False), "decky_old": old,
                # Only Game Mode's gamescope tells when a game has the screen to itself: the panel lives there.
                "game_frames": _vkcap_there()}

    async def install_luch(self):
        """Fetch Luch (a Flatpak), set the service up and start it: what the installer on the site does, from the panel."""
        if not _inst["running"]:
            asyncio.create_task(_run_install())

    async def start_service(self):
        """Start luchd by hand: the panel offers it when luchd has not come up on its own."""
        r = await asyncio.to_thread(_as_user, "systemctl", "--user", "start", "luchd-flatpak.service")
        return r.returncode == 0

    async def install_status(self):
        return dict(_inst)

    async def choose(self, rid: str, source: str, size: str):
        data = _load()
        data[rid] = {**data.get(rid, {}), "source": source, "size": size}
        _save(data)

    async def choose_codec(self, rid: str, codec: str):
        """auto, hevc or avc for this receiver: kept by luchd (so it holds for every front-end) and here as a fallback."""
        data = _load()
        data[rid] = {**data.get(rid, {}), "codec": codec}
        _save(data)
        try:
            _call("SetCodec", "ss", rid, codec)
        except RuntimeError:  # an older luchd without SetCodec
            pass

    async def choose_way(self, rid: str, way: str):
        """How this device is shown to: "auto" (luchd's best way) or one of its ways' kinds (luch, cast, airplay...)."""
        data = _load()
        data[rid] = {**data.get(rid, {}), "way": way}
        _save(data)

    async def input_question(self):
        """The open question, for a panel loaded after it was asked."""
        return _question

    async def answer_input(self, question: int, answer: str):
        """"once", "always" or "no". False when the question is closed already (its 60 s passed, the show ended)."""
        try:
            await asyncio.to_thread(_call, "AnswerInput", "us", question, answer)
            return True
        except RuntimeError as e:
            decky.logger.info(f"answer: {e}")
            return False

    async def set_input(self, rid: str, always: bool):
        """Whether a device controls this Deck without asking; from its next show."""
        way = next((w["id"] for w in _ways().get(rid, []) if w["kind"] == "luch"), rid)
        await asyncio.to_thread(_call, "SetInputChoice", "ss", way, "always" if always else "ask")

    async def start(self, rid: str, source: str, size: str):
        """Starts a show. {"pair": True} when the receiver asks for pairing first: it shows a code, the panel asks for
        it and hands it to pair(), which then starts the show."""
        w, h = size.split("x")
        await self.choose(rid, source, size)
        try:  # the saved choice of the video codec (an older luchd has no SetCodec: it picks by itself)
            _call("SetCodec", "ss", rid, _load().get(rid, {}).get("codec", "auto"))
        except RuntimeError:
            pass
        to = await asyncio.to_thread(_target, rid)
        try:
            # A TV may take its time to show a code (a Mac: 9.2 s; luchd waits 25).
            await asyncio.to_thread(_gdbus, "MirrorSized", to, source, int(w), int(h), timeout=45)
        except RuntimeError as e:
            if "asks for pairing" in str(e):
                return {"pair": True, "rule": code_rule(_pairing_state(to))}
            if "MirrorSized" not in str(e) and "UnknownMethod" not in str(e):
                decky.logger.info(f"start: {e}")
                # An older Decky part than the Flatpak: that, not luchd's words, is what to fix (the panel says how).
                old = await asyncio.to_thread(_decky_old)
                if old and source.startswith("fast"):
                    return {"error": str(e), "decky_old": old}
                return {"error": str(e)}
            _call("Mirror", "ss", to, source)  # an older luchd without MirrorSized: 1920x1080
        return {}

    async def pair(self, rid: str, code: str, source: str, size: str, password: bool = False):
        """The code the receiver shows (its digits; an AirPlay device's password as typed); then the show starts.
        {"error": ...} in words when it did not take."""
        to = await asyncio.to_thread(_target, rid)
        if not password:
            code = clean_code(code)
            if code is None:
                return {"error": "not a code", "pair": True, "rule": code_rule(_pairing_state(to))}
        try:
            await asyncio.to_thread(_gdbus, "Pair", to, code, timeout=60)
        except RuntimeError as e:
            # A wrong code ends that pairing: connecting again puts a new code on the TV (or says why it does not).
            decky.logger.info(f"pair: {e}")
            again = await self.start(rid, source, size)
            return {"error": again.get("error", str(e)), "pair": again.get("pair", False), "rule": again.get("rule")}
        return await self.start(rid, source, size)

    async def stop(self, rid: str):
        _call("StopMirror", "s", rid)

    async def set_local_audio(self, on: bool):
        _busctl("set-property", BUS, PATH, IFACE, "LocalAudio", "b", "true" if on else "false")

    async def set_dim_screen(self, on: bool):
        data = _load()
        data["dim_screen"] = on
        _save(data)
        if not on:
            _dim(False)

    async def _main(self):
        """Start the fast-mode grabber (a privileged luch-kms that only this user can talk to) and the screen dimmer."""
        global _dimmer_task, _asker_task
        _dim(False)   # a screen left dark by a crash comes back
        _clean_downloads()
        _dimmer_task = asyncio.create_task(_dim_loop())
        _asker_task = asyncio.create_task(_ask_loop())
        if _kill_stale_helpers():
            await asyncio.to_thread(_stop_all)
        if _installed():
            if not await asyncio.to_thread(_ensure_helper):
                asyncio.create_task(_refresh_root())
            try:
                await asyncio.to_thread(_heal_check)
            except Exception as e:
                decky.logger.error(f"self-heal: {e}")
            try:
                await asyncio.to_thread(_vkcap_register)
            except Exception as e:
                decky.logger.error(f"the games' layer: {e}")
            # luchd normally starts with the session; if it has not (the plugin was reloaded early), start it
            await asyncio.to_thread(_as_user, "systemctl", "--user", "start", "luchd-flatpak.service")
        _start_helper()

    async def _unload(self):
        global _helper, _dimmer_task, _asker_task
        if _dimmer_task:
            _dimmer_task.cancel()
            _dimmer_task = None
        if _asker_task:
            _asker_task.cancel()
            _asker_task = None
        _dim(False)
        if _helper:
            await asyncio.to_thread(_stop_all)
            _helper.terminate()
            _helper = None
        decky.logger.info("Luch plugin unloaded")
