"""The Toolforge files in deploy/: runibox.sh, and the example jobs.yaml.

runibox.sh is run with bash, with a stand-in for the toolforge command that
records what it was asked; the job's command is then run as Toolforge
would, with a stand-in for the bot that records its arguments.
"""

import json
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
import yaml

from infoboxsweep import cli
from infoboxsweep.tasks import INFOBOX, PHOTO

DEPLOY = Path(__file__).parent.parent / 'deploy'
RUNIBOX = DEPLOY / 'runibox.sh'

needs_bash = pytest.mark.skipif(shutil.which('bash') is None, reason='needs bash')

STAND_IN = '''#!/usr/bin/env python3
import json, sys
with open({log!r}, 'a') as log:
    log.write(json.dumps(sys.argv[1:]) + '\\n')
'''


@pytest.fixture
def toolforge(tmp_path):
    bin_dir, bot_dir = tmp_path / 'bin', tmp_path / "Zack's bot"
    (bot_dir / 'venv' / 'bin').mkdir(parents=True)
    bin_dir.mkdir()
    for path, log in [(bin_dir / 'toolforge', tmp_path / 'toolforge.log'),
                      (bot_dir / 'venv' / 'bin' / 'infoboxsweep', tmp_path / 'bot.log'),
                      (bot_dir / 'venv' / 'bin' / 'imagesweep', tmp_path / 'images.log')]:
        path.write_text(STAND_IN.format(log=str(log)))
        path.chmod(0o755)
    return tmp_path, bin_dir, bot_dir


def _env(toolforge, **extra):
    tmp_path, bin_dir, bot_dir = toolforge
    return {'PATH': f'{bin_dir}:/usr/bin:/bin', 'HOME': str(tmp_path),
            'INFOBOXSWEEP_DIR': str(bot_dir), **extra}


def bash(toolforge, function, *args, **env):
    script = f'source {shlex.quote(str(RUNIBOX))}; {function} "$@"'
    return subprocess.run(['bash', '-c', script, function, *args], env=_env(toolforge, **env),
                          capture_output=True, text=True)


def _read(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@needs_bash
@pytest.mark.parametrize(('function', 'log'), [('runibox', 'bot.log'),
                                               ('runimages', 'images.log')])
def test_each_task_has_its_command(toolforge, function, log):
    tmp_path, _, _ = toolforge
    assert bash(toolforge, function, '--dry-run').returncode == 0
    [call] = _read(tmp_path / 'toolforge.log')
    name = {'runibox': 'dry-needs-infobox', 'runimages': 'dry-images'}[function]
    assert call[:3] == ['jobs', 'run', name]
    subprocess.run(['sh', '-c', call[call.index('--command') + 1]], check=True)
    assert _read(tmp_path / log) == [['run', '--stop-file', f'stop/{name}']]


@needs_bash
@pytest.mark.parametrize(('args', 'name', 'bot_args'), [
    ((), 'needs-infobox', ['run', '--live', '--stop-file', 'stop/needs-infobox']),
    (('--max-edits', '10'), 'needs-infobox',
     ['run', '--live', '--stop-file', 'stop/needs-infobox', '--max-edits', '10']),
    (('--dry-run', '--limit', '50', '--summary-suffix', "it's done"), 'dry-needs-infobox',
     ['run', '--stop-file', 'stop/dry-needs-infobox', '--limit', '50',
      '--summary-suffix', "it's done"]),
])
def test_runibox(toolforge, args, name, bot_args):
    tmp_path, _, bot_dir = toolforge
    done = bash(toolforge, 'runibox', *args)
    assert done.returncode == 0, done.stderr
    [call] = _read(tmp_path / 'toolforge.log')
    assert call[:3] == ['jobs', 'run', name]
    assert call[call.index('--image') + 1] == 'python3.13'
    command = call[call.index('--command') + 1]
    # Run the job's command as Toolforge would, with the stand-in bot.
    subprocess.run(['sh', '-c', command], check=True)
    [ran] = _read(tmp_path / 'bot.log')
    assert ran == bot_args
    cli._build_parser().parse_args(ran)   # one the bot understands


@needs_bash
def test_stopibox(toolforge):
    tmp_path, _, bot_dir = toolforge
    stop = bot_dir / 'stop' / 'needs-infobox'

    def bot_stops():
        for _ in range(100):
            if stop.exists():
                stop.unlink()
                return
            time.sleep(0.05)
    thread = threading.Thread(target=bot_stops)
    thread.start()
    done = bash(toolforge, 'stopibox')
    thread.join()
    assert done.returncode == 0 and 'needs-infobox has stopped' in done.stdout


@needs_bash
def test_stopibox_gives_up(toolforge):
    _, _, bot_dir = toolforge
    done = bash(toolforge, 'stopibox', '--dry-run', INFOBOXSWEEP_STOP_WAIT='0')
    assert done.returncode == 1 and "dry-needs-infobox hasn't stopped" in done.stderr
    assert not (bot_dir / 'stop' / 'dry-needs-infobox').exists()
    done = bash(toolforge, 'stopimages', INFOBOXSWEEP_STOP_WAIT='0')
    assert done.returncode == 1 and "images hasn't stopped" in done.stderr
    done = bash(toolforge, 'stopimages', 'extra')
    assert done.returncode == 2 and 'usage: stopimages' in done.stderr


def test_jobs_example():
    jobs = yaml.safe_load((DEPLOY / 'jobs.example.yaml').read_text())
    assert jobs
    for job in jobs:
        assert job['image'] == 'python3.13' and job['emails'] == 'onfailure'
        cd, run = job['command'].split(' && ')
        assert cd == 'cd ~/InfoboxSweep'
        program, *args = shlex.split(run)
        task = {'venv/bin/infoboxsweep': INFOBOX, 'venv/bin/imagesweep': PHOTO}[program]
        cli._build_parser(task).parse_args(args)
        assert f'stop/{job["name"]}' in args


OTHER_STOP = 'stop() { echo "other stop: $*"; }\n'


def stop_script(toolforge, *args, before=''):
    """Run stop, with runibox.sh sourced after before (such as another stop)."""
    tmp_path, bin_dir, bot_dir = toolforge
    script = before + f'source {shlex.quote(str(RUNIBOX))}; source {shlex.quote(str(RUNIBOX))}; ' \
        'stop "$@"'
    return subprocess.run(['bash', '-c', script, 'stop', *args], capture_output=True, text=True,
                          env=_env(toolforge, INFOBOXSWEEP_STOP_WAIT='1'))


@needs_bash
@pytest.mark.parametrize(('job', 'name'), [('images', 'images'), ('needs-infobox', 'needs-infobox'),
                                           ('dry-images', 'dry-images'),
                                           ('ibox-daily', 'ibox-daily')])
def test_stop_our_jobs_by_their_stop_files(toolforge, job, name):
    tmp_path, _, bot_dir = toolforge
    stop = bot_dir / 'stop' / name

    def bot_stops():
        for _ in range(100):
            if stop.exists():
                stop.unlink()
                return
            time.sleep(0.02)
    thread = threading.Thread(target=bot_stops)
    thread.start()
    done = stop_script(toolforge, job, before=OTHER_STOP)
    thread.join()
    assert done.returncode == 0 and f'{name} has stopped' in done.stdout
    assert not (tmp_path / 'toolforge.log').exists()


@needs_bash
def test_stop_hands_other_jobs_on(toolforge):
    done = stop_script(toolforge, 'dep-infobox-foo', before=OTHER_STOP)
    assert done.stdout == 'other stop: dep-infobox-foo\n'
    done = stop_script(toolforge, '--now', 'images', before=OTHER_STOP)
    assert done.stdout == 'other stop: --now images\n'


@needs_bash
def test_stop_without_another_stop(toolforge):
    tmp_path, _, _ = toolforge
    done = stop_script(toolforge, '--now', 'images')
    assert done.returncode == 0 and _read(tmp_path / 'toolforge.log') == [
        ['jobs', 'delete', 'images']]
    assert stop_script(toolforge).returncode == 2
