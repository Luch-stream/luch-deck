"""The Decky backend runs as root (plugin.json: "root"). What it starts or writes as root must not come from, or go
through, anything the Deck user can change: the user's Flatpak, the home folder (issue #26).

    python3 -m unittest discover -s decky/tests

Decky and aiohttp are stand-ins; root is the user running the test (TRUSTED_UIDS is widened to it).
"""
import getpass
import importlib.util
import os
import pathlib
import shutil
import stat
import sys
import tempfile
import threading
import atexit
import types
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
# Not under /tmp: a folder anyone can write is never trusted, and root's files there would not count as root's.
TMP = pathlib.Path(tempfile.mkdtemp(prefix=".luch-decky-test-", dir=os.path.expanduser("~"))).resolve()
atexit.register(shutil.rmtree, TMP, True)


def load(main_py):
    decky = types.ModuleType("decky")
    decky.DECKY_USER = getpass.getuser()
    decky.DECKY_PLUGIN_DIR = str(TMP / "plugin")
    decky.DECKY_PLUGIN_SETTINGS_DIR = str(TMP / "settings")
    decky.logger = mock.MagicMock()
    sys.modules["decky"] = decky
    sys.modules.setdefault("aiohttp", types.ModuleType("aiohttp"))
    spec = importlib.util.spec_from_file_location("luch_decky_main", main_py)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


main = load(HERE.parent / "main.py")


def widen_trust(test):
    """The test's own files stand for root's."""
    if hasattr(main, "TRUSTED_UIDS"):
        p = mock.patch.object(main, "TRUSTED_UIDS", (0, os.getuid()))
        p.start()
        test.addCleanup(p.stop)


def manifest(store):
    """What luch-deck-root.sh install writes: the SHA-256 of every file of root's copy, as sha256sum prints them."""
    import hashlib
    lines = []
    for f in sorted((store / "helper").rglob("*")):
        if f.is_file():
            lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(store)}\n")
    (store / "manifest").write_text("".join(lines))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(dir=TMP))
        os.chmod(self.dir, 0o755)
        widen_trust(self)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def helper(self, folder, text="ok"):
        folder.mkdir(parents=True, exist_ok=True)
        exe = folder / "luch-kms"
        exe.write_text(f"#!/bin/sh\necho {text}\n")
        exe.chmod(0o755)
        (folder / "libavcodec.so.61").write_text("lib")
        manifest(folder.parent)
        return exe


class TheHelperRootStarts(Base):
    def test_the_users_flatpak_is_never_copied_or_started(self):
        # The user's Flatpak, with a helper a program of the user's put there.
        loc = self.dir / "home/.local/share/flatpak/app/toxblh.luch.Luch/current/active"
        self.helper(loc / "files/share/luch/helper", "EVIL")
        plugin_helper = self.dir / "plugin/helper"
        with mock.patch.object(main, "_location", return_value=str(loc), create=True), \
                mock.patch.object(main, "HELPER_DIR", str(plugin_helper)), \
                mock.patch.object(main, "HELPER", str(self.dir / "store/helper/luch-kms"), create=True), \
                mock.patch.object(main, "_installed", return_value=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._ensure_helper()
            main._start_helper()
        self.assertFalse((plugin_helper / "luch-kms").exists(), "the user's helper was copied")
        for call in popen.call_args_list:
            self.assertNotIn("EVIL", (pathlib.Path(call.args[0][0]).read_text()), "the user's helper was started")
        popen.assert_not_called()

    def test_roots_helper_is_started_with_its_own_libraries(self):
        exe = self.helper(self.dir / "store/helper")
        with mock.patch.object(main, "HELPER", str(exe), create=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._start_helper()
        popen.assert_called_once()
        argv, env = popen.call_args.args[0], popen.call_args.kwargs["env"]
        self.assertEqual(argv[0], str(exe))
        self.assertEqual(env["LD_LIBRARY_PATH"], str(exe.parent))

    def test_the_helper_takes_nothing_of_the_users_home_from_its_environment(self):
        # Mesa (EGL) in the root helper reads drirc and its shader cache from HOME and XDG_*.
        exe = self.helper(self.dir / "store/helper")
        user_env = {"HOME": "/home/deck", "XDG_CACHE_HOME": "/home/deck/.cache", "XDG_CONFIG_HOME": "/home/deck/.config",
                    "XDG_DATA_DIRS": "/home/deck/.local/share", "LD_PRELOAD": "/home/deck/evil.so"}
        with mock.patch.dict(main.os.environ, user_env), \
                mock.patch.object(main, "HELPER", str(exe), create=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._start_helper()
        env = popen.call_args.kwargs["env"]
        self.assertEqual(env["HOME"], "/root")
        self.assertEqual(env["MESA_SHADER_CACHE_DISABLE"], "true")
        self.assertEqual([k for k in env if k.startswith("XDG_")], [])
        self.assertNotIn("LD_PRELOAD", env)

    def test_a_helper_others_can_write_is_not_started(self):
        exe = self.helper(self.dir / "store/helper")
        for weak in (lambda: exe.chmod(0o777), lambda: (self.dir / "store/helper").chmod(0o777)):
            exe.chmod(0o755)
            (self.dir / "store/helper").chmod(0o755)
            weak()
            with mock.patch.object(main, "HELPER", str(exe), create=True), \
                    mock.patch.object(main.subprocess, "Popen") as popen, \
                    mock.patch.object(main, "_helper", None):
                main._start_helper()
            popen.assert_not_called()

    def test_a_helper_through_a_link_is_not_started(self):
        real = self.helper(self.dir / "real/helper")
        (self.dir / "store").mkdir()
        (self.dir / "store/helper").symlink_to(real.parent)
        with mock.patch.object(main, "HELPER", str(self.dir / "store/helper/luch-kms"), create=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._start_helper()
        popen.assert_not_called()

    def test_a_library_of_someone_elses_is_not_loaded(self):
        exe = self.helper(self.dir / "store/helper")
        (exe.parent / "libavcodec.so.61").chmod(0o666)
        with mock.patch.object(main, "HELPER", str(exe), create=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._start_helper()
        popen.assert_not_called()


class TheHelperMatchesItsManifest(Base):
    """Root's copy of the helper is started only as the release root checked made it: every file in its folder is
    listed in root's manifest with that SHA-256 (LD_LIBRARY_PATH points at the folder: a file there is loaded)."""

    def start(self, exe):
        with mock.patch.object(main, "HELPER", str(exe), create=True), \
                mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main, "_helper", None):
            main._start_helper()
        return popen

    def test_a_helper_as_installed_is_started(self):
        self.start(self.helper(self.dir / "store/helper")).assert_called_once()

    def test_a_changed_library_is_not_loaded(self):
        exe = self.helper(self.dir / "store/helper")
        (exe.parent / "libavcodec.so.61").write_text("changed")
        self.start(exe).assert_not_called()

    def test_a_changed_helper_is_not_started(self):
        exe = self.helper(self.dir / "store/helper")
        exe.write_text("#!/bin/sh\necho changed\n")
        self.start(exe).assert_not_called()

    def test_a_file_the_manifest_does_not_list_is_not_loaded(self):
        exe = self.helper(self.dir / "store/helper")
        (exe.parent / "libEGL.so.1").write_text("extra")
        self.start(exe).assert_not_called()

    def test_a_file_the_manifest_lists_but_is_gone_is_refused(self):
        exe = self.helper(self.dir / "store/helper")
        (exe.parent / "libavcodec.so.61").unlink()
        self.start(exe).assert_not_called()

    def test_no_manifest_no_helper(self):
        exe = self.helper(self.dir / "store/helper")
        (self.dir / "store/manifest").unlink()
        self.start(exe).assert_not_called()

    def test_a_manifest_others_can_write_is_not_trusted(self):
        exe = self.helper(self.dir / "store/helper")
        (self.dir / "store/manifest").chmod(0o666)
        self.start(exe).assert_not_called()


class RootUnpacksOnlyTheCheckedRelease(Base):
    """_install_root unpacks luch.flatpak as root: only the file whose SHA-256 was checked, from a folder only root
    can change (a sticky folder such as /var/tmp above it is fine: no one else can move root's folder in it)."""

    def bundle(self, parent_mode=0o755, body=b"release"):
        import hashlib
        parent = self.dir / "var-tmp"
        parent.mkdir()
        parent.chmod(parent_mode)
        work = parent / "luch-install-x"
        work.mkdir()
        work.chmod(0o755)
        path = work / "luch.flatpak"
        path.write_bytes(body)
        path.chmod(0o644)
        return path, hashlib.sha256(body).hexdigest()

    def install(self, path, sha):
        ok = mock.Mock(returncode=0, stdout="0" * 64, stderr="")
        with mock.patch.object(main.subprocess, "run", return_value=ok) as run, \
                mock.patch.object(main, "_writes_manifest", return_value=True):
            main._install_root(str(path), sha)
        return run

    def test_a_release_that_writes_no_manifest_is_not_installed(self):
        path, sha = self.bundle()
        ok = mock.Mock(returncode=0, stdout="0" * 64, stderr="")
        with mock.patch.object(main.subprocess, "run", return_value=ok) as run, self.assertRaises(RuntimeError):
            main._install_root(str(path), sha)
        self.assertFalse(any("install" in c.args[0][2:] for c in run.call_args_list if c.args[0][0] == "bash"))

    def test_writes_manifest(self):
        new, old = self.dir / "new.sh", self.dir / "old.sh"
        new.write_text("x\nverify_store() {\n")
        old.write_text("x\n# verify_store() is not here\n")
        self.assertTrue(main._writes_manifest(str(new)))
        self.assertFalse(main._writes_manifest(str(old)))
        self.assertFalse(main._writes_manifest(str(self.dir / "missing.sh")))

    def test_the_checked_file_is_unpacked(self):
        path, sha = self.bundle()
        run = self.install(path, sha)
        self.assertIn(str(path), run.call_args_list[0].args[0])

    def test_a_sticky_folder_above_is_fine(self):
        path, sha = self.bundle(0o1777)
        self.install(path, sha)

    def test_a_file_that_changed_after_the_download_is_refused(self):
        path, sha = self.bundle()
        path.write_bytes(b"something else")
        self.refused(path, sha)

    def refused(self, path, sha):
        with mock.patch.object(main.subprocess, "run") as run, self.assertRaises(RuntimeError):
            main._install_root(str(path), sha)
        run.assert_not_called()

    def test_a_hash_that_is_not_one_is_refused(self):
        path, _ = self.bundle()
        self.refused(path, "not-a-hash")

    def test_a_folder_above_others_can_write_is_refused(self):
        path, sha = self.bundle(0o777)
        self.refused(path, sha)

    def test_a_group_writable_folder_above_is_refused(self):
        path, sha = self.bundle(0o775)
        self.refused(path, sha)

    def test_a_linked_folder_above_is_refused(self):
        path, sha = self.bundle()
        (self.dir / "linked").symlink_to(path.parent.parent)
        self.refused(self.dir / "linked" / path.parent.name / path.name, sha)

    def test_something_other_than_a_file_is_refused(self):
        path, sha = self.bundle()
        path.unlink()
        os.mkfifo(path)
        self.refused(path, sha)

    def test_a_file_others_can_write_is_refused(self):
        path, sha = self.bundle()
        path.chmod(0o666)
        self.refused(path, sha)

    def test_a_link_is_refused(self):
        path, sha = self.bundle()
        link = path.parent / "link.flatpak"
        link.symlink_to(path)
        self.refused(link, sha)


class TheHomeFolder(Base):
    def test_the_service_is_written_by_the_user_not_by_root(self):
        unit = self.dir / "home/.config/systemd/user/luchd-flatpak.service"
        runs = []

        def as_user(*args, **kw):
            runs.append((args, kw))
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(main, "UNIT_FILE", str(unit)), \
                mock.patch.object(main, "_as_user", side_effect=as_user), \
                mock.patch.object(main.shutil, "chown") as chown, \
                mock.patch.object(main.subprocess, "run"), \
                mock.patch("builtins.open", side_effect=self.no_root_writes_in(self.dir / "home")):
            main._enable_service()
        chown.assert_not_called()
        self.assertTrue(any(str(unit) in map(str, a) for a, _ in runs), "the unit was not written as the user")
        self.assertTrue(any(main.UNIT == kw.get("input") for _, kw in runs), "the unit text was not handed over")

    def no_root_writes_in(self, home):
        real_open = open

        def guarded(path, mode="r", *a, **kw):
            if any(c in mode for c in "wax+") and str(path).startswith(str(home)):
                raise AssertionError(f"root wrote {path}")
            return real_open(path, mode, *a, **kw)
        return guarded

    def test_settings_are_not_written_through_a_link(self):
        settings = self.dir / "settings/settings.json"
        settings.parent.mkdir()
        victim = self.dir / "victim"
        victim.write_text("root's file\n")
        settings.symlink_to(victim)
        with mock.patch.object(main, "SETTINGS", str(settings)):
            try:
                main._save({"dim_screen": True})
            except OSError:
                pass
        self.assertEqual(victim.read_text(), "root's file\n")


class TheSettingsFile(Base):
    """Decky's settings folder is in the user's home (~/homebrew/settings/<plugin>): root writes there."""

    def settings(self):
        return mock.patch.object(main, "SETTINGS", str(self.dir / "settings/Luch/settings.json"))

    def test_they_are_kept(self):
        with self.settings():
            main._save({"dim_screen": True})
            self.assertEqual(main._load(), {"dim_screen": True})
            main._save({"dim_screen": False})
            self.assertEqual(main._load(), {"dim_screen": False})
        self.assertEqual(sorted(os.listdir(self.dir / "settings/Luch")), ["settings.json"])

    def test_not_written_through_a_linked_folder(self):
        # ~/homebrew/settings/Luch made a link to a folder of root's: no settings.json may appear there.
        victim = self.dir / "victim"
        victim.mkdir(mode=0o700)
        (self.dir / "settings").mkdir()
        (self.dir / "settings/Luch").symlink_to(victim)
        with self.settings():
            with self.assertRaises(OSError):
                main._save({"dim_screen": True})
            self.assertEqual(main._load(), {})
        self.assertEqual(os.listdir(victim), [])

    def test_not_written_through_a_linked_folder_higher_up(self):
        victim = self.dir / "victim"
        (victim / "Luch").mkdir(parents=True)
        (self.dir / "settings").symlink_to(victim)
        with self.settings():
            with self.assertRaises(OSError):
                main._save({"dim_screen": True})
        self.assertEqual(os.listdir(victim / "Luch"), [])

    def test_a_file_linked_there_is_replaced_not_cut_short(self):
        # settings.json as a symbolic or a hard link to another file: that file stays as it was.
        folder = self.dir / "settings/Luch"
        folder.mkdir(parents=True)
        for link in (os.symlink, os.link):
            victim = self.dir / "victim-file"
            victim.write_text("root's file\n")
            (folder / "settings.json").unlink(missing_ok=True)
            link(victim, folder / "settings.json")
            with self.settings():
                main._save({"dim_screen": True})
            self.assertEqual(victim.read_text(), "root's file\n")
            self.assertFalse((folder / "settings.json").is_symlink())
            victim.unlink()


class WhatTheUserMayPutThere(Base):
    def test_a_fifo_as_settings_json_does_not_hang_root(self):
        folder = self.dir / "settings/Luch"
        folder.mkdir(parents=True)
        os.mkfifo(folder / "settings.json")
        done = []
        t = threading.Thread(target=lambda: done.append(main._load()), daemon=True)
        with mock.patch.object(main, "SETTINGS", str(folder / "settings.json")):
            t.start()
            t.join(5)
        self.assertEqual(done, [{}], "reading the settings hung on a FIFO")

    def test_downloads_left_behind_are_cleaned_but_nothing_through_a_link(self):
        downloads = self.dir / "var-tmp"
        (downloads / "luch-install-old/x").mkdir(parents=True)
        victim = self.dir / "victim"
        victim.mkdir()
        (victim / "keep").write_text("keep")
        (downloads / "luch-install-link").symlink_to(victim)
        (downloads / "other").mkdir()
        with mock.patch.object(main, "DOWNLOADS", str(downloads)):
            main._clean_downloads()
        self.assertEqual(sorted(os.listdir(downloads)), ["luch-install-link", "other"])
        self.assertTrue((victim / "keep").exists())


class FakeResponse:
    def __init__(self, body):
        self.body, self.headers = body, {"Content-Length": str(len(body or b""))}
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        if self.body is None:
            raise RuntimeError("404")

    async def read(self, n=-1):
        return self.body[:n] if n >= 0 else self.body

    async def iter_chunked(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]


class FakeSession:
    def __init__(self, files):
        self.files = files

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def get(self, url, timeout=None):
        return FakeResponse(self.files.get(url))


class OnlyThePublishedRelease(Base):
    def download(self, files):
        import asyncio
        import hashlib
        files = {u: b for u, b in files.items()}
        aio = types.SimpleNamespace(ClientSession=lambda connector=None: FakeSession(files),
                                    TCPConnector=lambda ssl=None: None, ClientTimeout=lambda total=None: None)
        with mock.patch.object(main, "aiohttp", aio), mock.patch.object(main, "_ssl_context", return_value=None), \
                mock.patch.object(main, "RELEASES", ["https://gh", "https://als"]):
            return asyncio.run(main._download_into(str(self.dir)))

    def test_a_source_behind_is_not_taken_for_the_published_release(self):
        import hashlib
        new, old = b"release 2", b"release 1"
        sha = lambda b: (hashlib.sha256(b).hexdigest() + "  luch.flatpak\n").encode()
        with self.assertRaises(RuntimeError):
            # GitHub publishes 2 but cannot serve it; ALS is still at 1 (its own SHA-256 matches its file)
            self.download({"https://gh/luch.flatpak.sha256": sha(new),
                           "https://als/luch.flatpak.sha256": sha(old), "https://als/luch.flatpak": old})
        path, got = self.download({"https://gh/luch.flatpak.sha256": sha(new),
                                   "https://als/luch.flatpak.sha256": sha(old), "https://als/luch.flatpak": new})
        self.assertEqual(got, hashlib.sha256(new).hexdigest())


class Trusted(Base):
    def test_trusted(self):
        exe = self.helper(self.dir / "store/helper")
        self.assertTrue(main._trusted(str(exe)))
        exe.chmod(0o775)
        self.assertFalse(main._trusted(str(exe)))
        self.assertFalse(main._trusted(str(self.dir / "missing")))

    def test_someone_elses_file_is_not_trusted(self):
        exe = self.helper(self.dir / "store/helper")
        with mock.patch.object(main, "TRUSTED_UIDS", (0,)):
            self.assertEqual(main._trusted(str(exe)), os.getuid() == 0)


class PairingCodes(unittest.TestCase):
    """The code field's rule from luchd's pairing state, and what goes to luchd: a Luch receiver's six digits, an
    AirPlay TV's 4 to 8 (an LG webOS TV shows 4), a password as typed. As luch-parity's spec/pair_codes.json."""

    def test_the_rule_follows_luchds_state(self):
        self.assertEqual(main.code_rule({"step": "code", "digits": 6}), {"min": 6, "max": 6, "hint": 6, "password": False})
        self.assertEqual(main.code_rule({"step": "code", "way": "airplay", "min_digits": 4, "max_digits": 8,
                                         "hint_digits": 4}), {"min": 4, "max": 8, "hint": 4, "password": False})
        self.assertEqual(main.code_rule({"step": "code", "min_digits": 4, "max_digits": 8})["hint"], None)
        # luchd 0.7.0 says an AirPlay TV's code has 4 digits
        self.assertEqual(main.code_rule({"step": "code", "digits": 4, "way": "airplay"})["max"], 4)
        self.assertTrue(main.code_rule({"step": "password", "way": "airplay"})["password"])
        self.assertEqual(main.code_rule({})["min"], 6)
        self.assertEqual(main.code_rule(None)["min"], 6)

    def test_typed_codes(self):
        self.assertEqual(main.clean_code(" 12 34 "), "1234")
        self.assertEqual(main.clean_code("1-2-3-4\r\n"), "1234")
        self.assertIsNone(main.clean_code("12a4"))
        self.assertIsNone(main.clean_code("\uff11\uff12\uff13\uff14"))
        self.assertIsNone(main.clean_code(""))

    def test_a_tv_asking_for_its_code_brings_its_rule(self):
        p = main.Plugin()
        state = {"step": "code", "way": "airplay", "min_digits": 4, "max_digits": 8, "hint_digits": 4}

        def gdbus(method, *a, **k):
            raise RuntimeError("Living room TV asks for pairing")

        with mock.patch.object(main, "_gdbus", gdbus), \
                mock.patch.object(main, "_call", lambda m, *a, **k: {"data": [__import__("json").dumps(state)]}), \
                mock.patch.object(main.Plugin, "choose", mock.AsyncMock()):
            import asyncio
            got = asyncio.run(p.start("airplay:a28cc9004060", "screen", "1920x1080"))
            self.assertEqual(got, {"pair": True, "rule": {"min": 4, "max": 8, "hint": 4, "password": False}})
            # letters are not a code: nothing goes to the TV
            got = asyncio.run(p.pair("airplay:a28cc9004060", "12a4", "screen", "1920x1080"))
            self.assertTrue(got["pair"])


class TheDeckyPartBehindTheFlatpak(Base):
    """A Flatpak updated alone (luchctl update, a hand install) leaves this plugin and the root helper of an older
    release: the fast mode then waits for a helper that does not understand luchd. The panel says so, and the
    self-heal is started to bring them along; a timer of the heal that went missing is put back."""

    A, B = "a" * 64, "b" * 64

    def setUp(self):
        super().setUp()
        self.store = self.dir / "store"
        self.store.mkdir()
        (self.store / "release").write_text(f"sha256={'c' * 64}\ncommit={self.A}\n")
        self.script = self.store / "luch-deck-root.sh"
        self.script.write_text("#!/bin/bash\n")
        self.etc = self.dir / "etc"
        self.etc.mkdir()
        for name, value in (("STORE", str(self.store)), ("ROOT_SCRIPT", str(self.script)),
                            ("HEAL_CONF", str(self.etc / "heal.conf")), ("HEAL_TIMER", str(self.etc / "heal.timer")),
                            ("HEAL_SERVICE", str(self.etc / "heal.service")), ("_healed_at", 0.0),
                            ("_user_commit_cache", (0.0, ""))):
            p = mock.patch.object(main, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (("_installed", True), ("_mirroring", False)):
            p = mock.patch.object(main, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def user(self, commit):
        p = mock.patch.object(main, "_user_commit", return_value=commit)
        p.start()
        self.addCleanup(p.stop)

    def test_the_same_release_is_not_old(self):
        self.user(self.A)
        self.assertEqual(main._decky_old(), "")

    def test_a_newer_flatpak_with_the_heal_there_is_being_updated(self):
        self.user(self.B)
        (self.etc / "heal.service").write_text("[Service]\n")
        self.assertEqual(main._decky_old(), "updating")

    def test_without_the_heal_only_a_reinstall_brings_it(self):
        self.user(self.B)
        self.assertEqual(main._decky_old(), "reinstall")

    def test_a_build_root_saw_and_left_alone_is_not_old(self):
        self.user(self.B)
        (self.store / "release").write_text(f"commit={self.A}\nseen={self.B}\n")
        self.assertEqual(main._decky_old(), "")

    def test_a_release_file_others_can_write_is_not_believed(self):
        self.user(self.A)
        (self.store / "release").chmod(0o666)
        self.assertEqual(main._decky_old(), "reinstall")

    def test_the_heal_is_started_once_not_at_every_check(self):
        self.user(self.B)
        (self.etc / "heal.service").write_text("[Service]\n")
        with mock.patch.object(main.subprocess, "run", return_value=mock.Mock(returncode=0, stderr="")) as run:
            main._heal_check()
            main._heal_check()
        starts = [c for c in run.call_args_list if c.args[0][:2] == ["systemctl", "start"]]
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0].args[0], ["systemctl", "start", "--no-block", "luch-deckyheal.service"])

    def test_not_during_a_show(self):
        self.user(self.B)
        (self.etc / "heal.service").write_text("[Service]\n")
        with mock.patch.object(main, "_mirroring", return_value=True), \
                mock.patch.object(main.subprocess, "run") as run:
            main._heal_check()
        run.assert_not_called()

    def test_a_missing_timer_is_put_back_by_roots_script(self):
        self.user(self.A)
        (self.etc / "heal.conf").write_text("LUCH_USER=deck\n")
        with mock.patch.object(main.subprocess, "run", return_value=mock.Mock(returncode=0, stderr="")) as run:
            main._heal_check()
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["bash", str(self.script), "units"])

    def test_a_script_others_can_write_is_not_run(self):
        self.user(self.A)
        (self.etc / "heal.conf").write_text("LUCH_USER=deck\n")
        self.script.chmod(0o666)
        with mock.patch.object(main.subprocess, "run") as run:
            main._heal_check()
        run.assert_not_called()

    def test_a_deck_never_set_up_gets_no_timer(self):
        self.user(self.A)
        with mock.patch.object(main.subprocess, "run") as run:
            main._heal_check()
        run.assert_not_called()

    def test_a_fast_show_that_fails_says_the_decky_part_is_old(self):
        self.user(self.B)

        def gdbus(method, *a, **k):
            raise RuntimeError("Error: Timeout was reached")

        import asyncio
        with mock.patch.object(main, "_gdbus", gdbus), mock.patch.object(main, "_call", mock.Mock()), \
                mock.patch.object(main.Plugin, "choose", mock.AsyncMock()):
            got = asyncio.run(main.Plugin().start("tv", "fast", "1920x1080"))
            self.assertEqual(got.get("decky_old"), "reinstall")
            got = asyncio.run(main.Plugin().start("tv", "monitor", "1920x1080"))
            self.assertNotIn("decky_old", got)


class TheWayToADevice(unittest.IsolatedAsyncioTestCase):
    ROWS = [{"id": "mac", "transports": [
        {"kind": "luch", "id": "mac", "can": ["mirror", "media"]},
        {"kind": "airplay", "id": "airplay:1", "can": ["mirror"]},
        {"kind": "dlna", "id": "dlna:1", "can": ["media"]}]}]

    async def started_on(self, way, rows=None):
        asked = []

        def call(method, *a, **k):
            return {"data": [main.json.dumps(self.ROWS if rows is None else rows)]} if method == "Devices" else {"data": [[]]}
        saved = {"mac": {"way": way}} if way else {}
        with mock.patch.object(main, "_call", side_effect=call), mock.patch.object(main, "_load", return_value=saved), \
                mock.patch.object(main, "_save"), mock.patch.object(main, "_gdbus", side_effect=lambda *a, **k: asked.append(a)):
            await main.Plugin().start("mac", "fast", "1920x1080")
            await main.Plugin().pair("mac", "123456", "fast", "1920x1080")
        self.assertEqual([a[0] for a in asked], ["MirrorSized", "Pair", "MirrorSized"])
        self.assertEqual(len({a[1] for a in asked}), 1, "the code goes where the show does")
        return asked[0][1]

    async def test_the_chosen_way_is_asked_for_by_its_own_id(self):
        self.assertEqual(await self.started_on("airplay"), "airplay:1")
        self.assertEqual(await self.started_on("luch"), "mac")

    async def test_no_choice_or_one_that_is_gone_leaves_it_to_luchd(self):
        self.assertEqual(await self.started_on(None), "mac")
        self.assertEqual(await self.started_on("auto"), "mac")
        self.assertEqual(await self.started_on("miracast"), "mac")
        self.assertEqual(await self.started_on("dlna"), "mac", "a way that shows no screen")
        self.assertEqual(await self.started_on("airplay", rows=[]), "mac")


class MayItControlThisDeck(unittest.IsolatedAsyncioTestCase):
    """Game Mode has no notification server: luchd's question comes to the panel."""

    async def test_a_question_is_told_once_and_so_is_its_end(self):
        q = {"question": 3, "name": "Laptop", "devices": ["mouse"]}
        seen, answers = [], [q, q, {}, RuntimeError("no such method")]

        async def nxt(n):
            seen.append(n)
            if not answers:
                raise main.asyncio.CancelledError
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        emit, sleep = mock.AsyncMock(), mock.AsyncMock()
        with mock.patch.object(main, "_next_question", nxt), mock.patch.object(main.decky, "emit", emit, create=True), \
                mock.patch.object(main.asyncio, "sleep", sleep), mock.patch.object(main, "_question", {}):
            with self.assertRaises(main.asyncio.CancelledError):
                await main._ask_loop()
        self.assertEqual(seen, [0, 3, 3, 0, 0])
        self.assertEqual([c.args for c in emit.await_args_list], [("input_question", q), ("input_question", {})])
        self.assertEqual(sleep.await_args_list[-1].args, (10,), "an older luchd is not asked in a loop")

    async def test_the_choice_is_kept_under_the_way_luch_shows_by(self):
        rows = [{"id": "cast:1", "transports": [{"kind": "cast", "id": "cast:1", "can": ["mirror"]},
                                                {"kind": "luch", "id": "tv", "can": ["mirror"]}]}]
        call = mock.Mock(return_value={"data": [main.json.dumps(rows)]})
        with mock.patch.object(main, "_call", call):
            await main.Plugin().set_input("cast:1", True)
            call.assert_called_with("SetInputChoice", "ss", "tv", "always")
            await main.Plugin().set_input("cast:1", False)
            call.assert_called_with("SetInputChoice", "ss", "tv", "ask")

    async def test_an_answer_too_late_says_so(self):
        with mock.patch.object(main, "_call", side_effect=RuntimeError("closed")):
            self.assertFalse(await main.Plugin().answer_input(3, "once"))


class TheGamesLayer(Base):
    def register(self, home):
        def as_user(*args, **kw):
            return main.subprocess.run(args, capture_output=True, text=True)
        with mock.patch.object(main, "HOME", str(home)), mock.patch.object(main, "_as_user", side_effect=as_user):
            main._vkcap_register()

    def test_the_loader_is_told_of_the_flatpaks_library_by_its_whole_path(self):
        home = self.dir / "home folder"
        files = home / main.VKCAP
        files.mkdir(parents=True)
        (files / "libluch_vkcap.so").write_text("lib")
        (files / main.VKCAP_MANIFEST).write_text(
            '{"layer": {"library_path": "libluch_vkcap.so", "enable_environment": {"LUCH_VKCAPTURE": "1"}}}')
        self.register(home)
        self.register(home)  # again at every start: the same
        got = list((home / ".local/share/vulkan/implicit_layer.d").iterdir())
        self.assertEqual([f.name for f in got], [main.VKCAP_MANIFEST])
        layer = main.json.loads(got[0].read_text())["layer"]
        self.assertEqual(layer["library_path"], str(files / "libluch_vkcap.so"))
        self.assertEqual(layer["enable_environment"], {"LUCH_VKCAPTURE": "1"})

    def test_a_flatpak_without_the_layer_registers_nothing(self):
        self.register(self.dir)
        self.assertFalse((self.dir / ".local/share/vulkan").exists())


class Packaged(unittest.TestCase):
    def test_the_flatpak_carries_this_backend(self):
        packaged = HERE.parent / "flatpak/deck/decky-plugin/main.py"
        self.assertEqual(packaged.read_text(), (HERE.parent / "main.py").read_text(),
                         "copy main.py to flatpak/deck/decky-plugin/")


if __name__ == "__main__":
    unittest.main()
