#!/usr/bin/env python3
"""Build a self-contained, first-time-provisioning HILTester release locally.

Run at the HILTester repository root. Requires Docker with Linux ARM64 support.
Does not build images: optionally pulls a prebuilt image then docker-save's it.
"""
from __future__ import annotations
import argparse
import fnmatch
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent if TOOLS.name.lower() == "release_tools" else TOOLS
EXCLUDE_DIRS = {'.git', '.venv', 'venv', 'releases', '__pycache__', '.pytest_cache',
                '.mypy_cache', '.ruff_cache', 'build', 'dist', 'node_modules', '.hiltester',
                '.idea', '.vscode', 'starter-extracted'}
EXCLUDE_FILES = {'.env', '.env.local', 'credentials.json', 'secrets.json', 'id_ed25519',
                 'id_rsa', 'known_hosts', 'runner.env', 'starter.tar.gz'}
EXCLUDE_PATTERNS = ('*.pem', '*.key', '*.p12', '*.pfx', '*.pyc', '*.log', '*.uf2',
                    '*.elf', '*.bin', '*.img', '*.img.xz', '*.db', '*.sqlite', '.env.*')


def safe_file(rel: Path) -> bool:
    return not (any(part in EXCLUDE_DIRS for part in rel.parts)
                or rel.name in EXCLUDE_FILES
                or any(fnmatch.fnmatch(rel.name, pat) for pat in EXCLUDE_PATTERNS))


def add_tree(source: Path, dest: Path) -> int:
    count = 0
    for file in sorted(source.rglob('*')):
        rel = file.relative_to(source)
        if not safe_file(rel) or file.is_symlink() or not file.is_file():
            continue
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, out)
        count += 1
    return count


def invoke(*command: str) -> str:
    p = subprocess.run(list(command), text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"Command failed: {' '.join(command[:3])}: {p.stderr[-1500:]}")
    return p.stdout.strip()


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda: f.read(1024 * 1024), b''):
            result.update(buf)
    return result.hexdigest()


def copy_docker_tools(dest: Path) -> None:
    source = ROOT / 'Docker_tools'
    if not source.is_dir():
        raise RuntimeError(f'Missing Docker tools directory: {source}')
    if not add_tree(source, dest / 'Docker_tools'):
        raise RuntimeError(f'Docker tools directory has no packageable files: {source}')


def make_starter(tmp: Path) -> Path:
    stage = tmp / 'starter-stage'
    stage.mkdir()
    # Preserve optional user-facing template extras; root Host and workflows
    # are authoritative, so stale template/overlay paths cannot override them.
    existing = ROOT / 'starter'
    if existing.is_dir():
        add_tree(existing, stage)
    for name in ('Host', 'blink', 'blink2', 'Docker_tools'):
        shutil.rmtree(stage / name, ignore_errors=True)
    host = ROOT / 'Host'
    required = (
        'Hardware/Plant/blink/CMakeLists.txt',
        'Hardware/DUT/blink2/CMakeLists.txt',
        'Hardware/Plant/uart_injector/CMakeLists.txt',
        'Hardware/DUT/Thermostat2/CMakeLists.txt',
        'Hardware/TestPC/Test_Thermostat/test.py',
    )
    for name in required:
        if not (host / name).is_file():
            raise RuntimeError(f'Missing required Host source: {host / name}')
    add_tree(host, stage / 'Host')
    copy_docker_tools(stage)
    for name in ('Dockerfile', 'entrypoint.sh', 'compose.yaml', 'docker-compose.yml',
                 'docker-compose.yaml', 'compose.yml', 'README.md', '.dockerignore'):
        f = ROOT / name
        if f.is_file() and not f.is_symlink():
            shutil.copy2(f, stage / name)
    flows = stage / '.github/workflows'
    # Only user-facing workflows; never ship the developer image-build action.
    shutil.rmtree(flows, ignore_errors=True)
    flows.mkdir(parents=True)
    for name in ('main.yml', 'flash-thermostat.yml'):
        source = ROOT / '.github/workflows' / name
        if not source.is_file():
            raise RuntimeError(f'Missing starter workflow: {source}')
        shutil.copy2(source, flows / name)
    archive = tmp / 'starter.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        for f in sorted(stage.rglob('*')):
            if f.is_file():
                tar.add(f, f.relative_to(stage).as_posix(), recursive=False)
    return archive


def make_image(tmp: Path, tag: str, source: str, skip_pull: bool) -> Path:
    if not skip_pull:
        print(f'[release] Pulling existing ARM64 image {source}', flush=True)
        invoke('docker', 'pull', '--platform', 'linux/arm64', source)
    info = json.loads(invoke('docker', 'image', 'inspect', source))[0]
    if info.get('Architecture') != 'arm64' or info.get('Os') != 'linux':
        raise RuntimeError(f'Expected linux/arm64 image, got {info.get("Os")}/{info.get("Architecture")}')
    invoke('docker', 'tag', source, tag)
    raw = tmp / 'image.tar'
    invoke('docker', 'save', '-o', str(raw), tag)
    dest = tmp / 'runner-image.tar.gz'
    print('[release] Compressing Docker image archive (this can take time)', flush=True)
    with raw.open('rb') as inp, dest.open('wb') as output:
        with gzip.GzipFile(filename='', fileobj=output, mode='wb', compresslevel=3, mtime=0) as gz:
            shutil.copyfileobj(inp, gz, length=1024*1024)
    raw.unlink()
    return dest



def build_extension(stage: Path, version: str) -> dict:
    """Build the VS Code installer in the developer tree, bundle only the VSIX."""
    extension_root = ROOT / 'hiltester-vscode'
    package_path = extension_root / 'package.json'
    if not package_path.is_file():
        raise RuntimeError(f'VS Code extension package.json missing: {package_path}')
    package = json.loads(package_path.read_text(encoding='utf-8'))
    extension_version = version
    extension_name = package.get('name')
    if not extension_version or not extension_name:
        raise RuntimeError('Extension package.json must contain name and version')

    # npm installs as npm.cmd on Windows, and normally as npm on Linux/macOS.
    npm = shutil.which('npm.cmd') if os.name == 'nt' else shutil.which('npm')
    if not npm:
        raise RuntimeError('npm not found. Install Node.js LTS and reopen the terminal.')

    # Keep extension package.json and package-lock.json on the release version.
    subprocess.run([npm, 'version', version, '--no-git-tag-version',
                    '--allow-same-version'], cwd=extension_root, check=True)

    for args in [('install',), ('run', 'check'), ('run', 'package')]:
        print(f'[release] Extension: npm {" ".join(args)}', flush=True)
        subprocess.run([npm, *args], cwd=extension_root, check=True)

    vsix = extension_root / f'{extension_name}-{extension_version}.vsix'
    if not vsix.is_file() or vsix.stat().st_size == 0:
        raise RuntimeError(f'Extension packaging succeeded but expected VSIX is missing: {vsix}')
    copied = stage / vsix.name
    shutil.copy2(vsix, copied)
    print(f'[release] Included extension installer: {copied.name}', flush=True)
    return {'archive': copied.name, 'version': extension_version, 'sha256': sha256(copied)}


def main() -> None:
    parser = argparse.ArgumentParser(description='Create a complete HILTester provisioning release folder')
    parser.add_argument('--version', required=True)
    parser.add_argument('--comment', default='')
    parser.add_argument('--image', default='ghcr.io/dprime999/hiltester-runner:latest')
    parser.add_argument('--skip-pull', action='store_true', help='use already downloaded Docker image (no GHCR lookup)')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', args.version):
        parser.error('version must be alphanumeric with dots, hyphens, underscores')
    releases = ROOT / 'releases'
    releases.mkdir(exist_ok=True)
    dest = releases / ('HILTester-v' + args.version)
    if dest.exists():
        raise SystemExit(f'Release folder already exists, refusing overwrite: {dest}')
    stage = Path(tempfile.mkdtemp(prefix='.hiltester-release-', dir=releases))
    try:
        runtime = stage / 'interface'
        if not (ROOT / 'interface/backend/run_all.py').is_file():
            raise RuntimeError('run_all.py missing: apply the complete combined patch first')
        add_tree(ROOT / 'interface', runtime)
        if (ROOT / 'installation').is_dir():
            add_tree(ROOT / 'installation', stage / 'installation')
        copy_docker_tools(stage)
        # Build the VSIX first: fail before expensive Docker export if npm is broken.
        extension_info = build_extension(stage, args.version)
        # Include required runtime assets outside interface if present.
        starter = make_starter(stage)
        tag = 'hiltester-runner:release-' + args.version.lower()
        image_archive = make_image(stage, tag, args.image, args.skip_pull)
        shutil.copy2(TOOLS / 'release_launcher.py', stage / 'launch.py')
        manifest = {
            'schema_version': 1, 'version': args.version, 'comment': args.comment,
            'created_utc': datetime.now(timezone.utc).isoformat(),
            'starter': {'archive': 'starter.tar.gz', 'sha256': sha256(starter)},
            'vscode_extension': extension_info,
            'runner_image': {'reference': tag, 'archive': 'runner-image.tar.gz',
                             'sha256': sha256(image_archive), 'platform': 'linux/arm64'},
        }
        (stage / 'release.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        (stage / 'README.md').write_text(
            '# HILTester release ' + args.version + '\n\n' +
            'Unzip/extract this folder on a PC with Python 3.10+, git, SSH and Tailscale.\n\n' +
            'VS Code: Open this extracted folder, then Extensions > ... > Install from VSIX...\n' +
            'Select `' + extension_info['archive'] + '` and reload VS Code.\n' +
            'Open HILTester: Open Dashboard and select this release folder.\n\n' +
            'Docker_tools/ contains the Docker build and management files; a copy is also included in the starter archive.\n\n' +
            'Starter firmware and tests are under Host/Hardware; workflows are main.yml and flash-thermostat.yml.\n\n' +
            'Run `python launch.py deploy-test` to provision a new Pi and run the firmware workflow.\n' +
            'Normal `deploy` is available for provisioning without flashing firmware.\n' +
            'For a repeat dev test use `python interface/backend/clean.py --project demo --repo OWNER/REPO --pi-all --reset-progress` first.\n' +
            'Requires network for Raspberry Pi OS, GitHub, Tailscale and Docker installation. The runner image does not need GHCR.\n',
            encoding='utf-8')
        total = sum(f.stat().st_size for f in stage.rglob('*') if f.is_file())
        stage.rename(dest)
        print(f'[release] Created: {dest}\n[release] Size: {total / 1024**2:.2f} MiB ({total:,} bytes)')
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


if __name__ == '__main__':
    main()
