"""Shared pytest fixtures for the cfp_store.py library and CLI tests."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TEST_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TEST_DIR.parent
PLUGIN_DIR = SCRIPTS_DIR.parent
SEED_DIR = PLUGIN_DIR / "knowledge-base" / "profiles"
TEMPLATES_DIR = PLUGIN_DIR / "knowledge-base" / "templates"
CLI = SCRIPTS_DIR / "cfp_store.py"
TODAY = "2026-10-09"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


PATH_ENV_VARS = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "CFP_CONFIG_DIR", "CFP_DATA_DIR", "CFP_STORE")


def _real_config_files():
    """The developer's real config.json candidates, taken before any test changes the environment."""
    home = Path(os.path.expanduser("~"))
    files = {home / ".config" / "cc-cfp" / "config.json"}
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if os.path.isabs(xdg):
        files.add(Path(xdg) / "cc-cfp" / "config.json")
    cfp = os.environ.get("CFP_CONFIG_DIR", "").strip()
    if os.path.isabs(cfp):
        files.add(Path(cfp) / "config.json")
    return sorted(files)


REAL_CONFIG_FILES = _real_config_files()


def _snapshot(files):
    state = {}
    for path in files:
        try:
            state[str(path)] = path.read_bytes()
        except FileNotFoundError:
            state[str(path)] = None
        except OSError:
            # An unreadable real config must not break every test; compare its metadata instead.
            try:
                info = os.stat(path)
                state[str(path)] = ("stat", info.st_mode, info.st_size, info.st_mtime_ns)
            except OSError as error:
                state[str(path)] = ("error", error.errno)
    return state


@pytest.fixture(autouse=True)
def _isolate_from_real_config(tmp_path_factory, monkeypatch):
    """Every test runs with a scratch HOME and without the XDG/CFP path variables.

    A test that still writes the real config.json (for example by setting HOME
    or CFP_CONFIG_DIR back to real folders) fails at teardown.
    """
    before = _snapshot(REAL_CONFIG_FILES)
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("isolated-home")))
    for name in PATH_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    yield
    changed = [path for path, data in _snapshot(REAL_CONFIG_FILES).items() if data != before[path]]
    assert not changed, f"test changed the real user config: {', '.join(changed)}"


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    """Isolated HOME so tests never touch the real config or data folders.

    The XDG and CFP path variables of the developer's environment are removed
    as well, so they cannot redirect a test to real folders.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in PATH_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture
def tmp_store(tmp_path, tmp_home, monkeypatch):
    """Path to an uninitialized store; env CFP_STORE points at it."""
    store = tmp_path / "store"
    monkeypatch.setenv("CFP_STORE", str(store))
    return store


@pytest.fixture
def seeded_store(tmp_store):
    """Store initialized through the config init code path with the seed profiles."""
    from cfplib import config

    config.init_store(
        tmp_store,
        {
            "speaker_name": "Test Speaker",
            "speaker_company": "Example Corp",
            "voice_profile": "",
            "review_rounds": 3,
            "default_profile": "kubecon",
        },
        seed_dir=SEED_DIR,
    )
    return tmp_store


class CliResult:
    def __init__(self, completed):
        self.code = completed.returncode
        self.stdout = completed.stdout
        self.stderr = completed.stderr
        try:
            self.data = json.loads(completed.stdout) if completed.stdout.strip() else None
        except json.JSONDecodeError:
            self.data = None

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default) if isinstance(self.data, dict) else default


@pytest.fixture
def run_cli(tmp_store):
    """Invoke cfp_store.py in a subprocess with python3 -I and parse JSON stdout."""

    def _run(*args, expect_ok=True, today=TODAY, env=None):
        """``env`` entries override the environment; a ``None`` value removes the variable."""
        cmd = [sys.executable, "-I", str(CLI)]
        if today:
            cmd += ["--today", today]
        cmd += [str(a) for a in args]
        run_env = dict(os.environ)
        for name, value in (env or {}).items():
            if value is None:
                run_env.pop(name, None)
            else:
                run_env[name] = str(value)
        completed = subprocess.run(cmd, capture_output=True, text=True, env=run_env)
        result = CliResult(completed)
        if expect_ok:
            assert result.code == 0, f"exit {result.code}: stdout={completed.stdout!r} stderr={completed.stderr!r}"
            assert result.data is not None and result.data.get("ok") is True, completed.stdout
        return result

    return _run


@pytest.fixture
def write_json(tmp_path):
    """Write a dict to a JSON file inside tmp_path and return its path."""
    counter = {"n": 0}

    def _write(data, name=None):
        counter["n"] += 1
        path = tmp_path / (name or f"input-{counter['n']}.json")
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return _write


@pytest.fixture
def write_text(tmp_path):
    """Write text to a file inside tmp_path and return its path."""
    counter = {"n": 0}

    def _write(text, name=None):
        counter["n"] += 1
        path = tmp_path / (name or f"text-{counter['n']}.txt")
        path.write_text(text, encoding="utf-8")
        return path

    return _write
