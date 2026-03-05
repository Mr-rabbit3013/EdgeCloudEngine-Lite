#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Set UTF-8 encoding for stdout on Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')


PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Try encryptDist first, fallback to encrypted desktop_client
ENCRYPT_SOURCE = PROJECT_ROOT / 'encryptDist' / 'desktop_client'
if not ENCRYPT_SOURCE.exists():
    ENCRYPT_SOURCE = PROJECT_ROOT / 'desktop_client'
RUNTIME_SOURCE_ROOT = PROJECT_ROOT / 'desktop_client_original'
if not RUNTIME_SOURCE_ROOT.exists():
    RUNTIME_SOURCE_ROOT = PROJECT_ROOT / 'desktop_client'
DIST_DIR = PROJECT_ROOT / 'dist'


def read_project_metadata(setup_py_path: Path):
    text = setup_py_path.read_text(encoding='utf-8')
    name_match = re.search(r"name\s*=\s*['\"]([^'\"]+)['\"]", text)
    version_match = re.search(r"version\s*=\s*['\"]([^'\"]+)['\"]", text)
    name = name_match.group(1) if name_match else 'AutoBeeRobot'
    version = version_match.group(1) if version_match else '0.0.0'
    return name, version


def copy_tree_filtered(src: Path, dst: Path):
    """
    Copy encryptDist/desktop_client → stage/desktop_client
    Now includes uiautomation from encryptDist
    """
    src = src.resolve()
    for root, dirs, files in os.walk(src):
        rel_root = Path(root).relative_to(src)

        target_root = dst / rel_root
        target_root.mkdir(parents=True, exist_ok=True)

        for fname in files:
            src_file = Path(root) / fname
            dst_file = target_root / fname
            shutil.copy2(src_file, dst_file)


def mirror_pyarmor_runtime(staging_pkg_root: Path):
    """
    For every 'pyarmor_runtime_000000' directory, ensure it exists in staging with its contents.
    First try ENCRYPT_SOURCE, then fallback to RUNTIME_SOURCE_ROOT.
    """
    # First, try to copy from encrypted source (if exists)
    copied_dirs = set()
    if ENCRYPT_SOURCE.exists():
        for runtime_dir in ENCRYPT_SOURCE.rglob('pyarmor_runtime_000000'):
            rel = runtime_dir.relative_to(ENCRYPT_SOURCE)
            dst = staging_pkg_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(runtime_dir, dst)
            copied_dirs.add(str(rel))
    
    # Then, copy from original source for any missing directories
    if RUNTIME_SOURCE_ROOT.exists():
        for runtime_dir in RUNTIME_SOURCE_ROOT.rglob('pyarmor_runtime_000000'):
            rel = runtime_dir.relative_to(RUNTIME_SOURCE_ROOT)
            # Only copy if not already copied from encrypted source
            if str(rel) not in copied_dirs:
                dst = staging_pkg_root / rel
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(runtime_dir, dst)


def ensure_top_level_pyarmor_runtime(staging_root: Path):
    """
    Also provide a top-level package 'pyarmor_runtime_000000' in the wheel,
    so imports like `from pyarmor_runtime_000000 import __pyarmor__` succeed.
    First try ENCRYPT_SOURCE, then fallback to RUNTIME_SOURCE_ROOT.
    """
    # First try encrypted source
    source = None
    if ENCRYPT_SOURCE.exists():
        potential = ENCRYPT_SOURCE / 'pyarmor_runtime_000000'
        if potential.exists():
            source = potential
    # Fallback to original source
    if source is None and RUNTIME_SOURCE_ROOT.exists():
        potential = RUNTIME_SOURCE_ROOT / 'pyarmor_runtime_000000'
        if potential.exists():
            source = potential
    
    if source and source.exists():
        target = staging_root / 'pyarmor_runtime_000000'
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)


def ensure_runtime_modules(staging_pkg_root: Path):
    """
    Ensure plain-python runtime helpers exist in staging package.
    Copy from source tree: desktop_client/runtime → staging/desktop_client/runtime
    """
    source_runtime = RUNTIME_SOURCE_ROOT / 'runtime'
    target_runtime = staging_pkg_root / 'runtime'
    if source_runtime.exists():
        if target_runtime.exists():
            # merge copy: overwrite to ensure modules present
            for root, dirs, files in os.walk(source_runtime):
                rel = Path(root).relative_to(source_runtime)
                dst_root = target_runtime / rel
                dst_root.mkdir(parents=True, exist_ok=True)
                for f in files:
                    shutil.copy2(Path(root) / f, dst_root / f)
        else:
            shutil.copytree(source_runtime, target_runtime)


def write_setup_py(staging_root: Path, package_name: str, version: str):
    setup_py = staging_root / 'setup.py'
    content = f"""
#!/usr/bin/env python
# -*- coding: utf-8 -*-
from setuptools import setup, find_packages

setup(
    name='{package_name}',
    version='{version}',
    description='RPA Framework - Desktop Client SDK (pyarmor runtime wheel)',
    long_description='Encrypted wheel with pyarmor runtime, built from encryptDist',
    long_description_content_type='text/markdown',
    license='Apache License 2.0',
    url='https://www.autobeeagents.com',
    packages=find_packages(),
    include_package_data=True,
    package_data={{
        '': ['*.pyd', '*.so', '*.dll'],
    }},
    zip_safe=False,
)
""".lstrip()
    setup_py.write_text(content, encoding='utf-8')


def build_wheel(staging_root: Path):
    # Build wheel in staging_root; copy result to project dist
    env = os.environ.copy()
    cmd = [sys.executable, 'setup.py', 'bdist_wheel', '--dist-dir', str(staging_root / 'dist')]
    subprocess.check_call(cmd, cwd=str(staging_root), env=env)
    built_dist = staging_root / 'dist'
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    for f in built_dist.glob('*.whl'):
        shutil.copy2(f, DIST_DIR / f.name)
        print(f'Wheel copied to: {DIST_DIR / f.name}')


def main():
    # Check if encryptDist exists
    if not ENCRYPT_SOURCE.exists():
        print(f'[ERROR] Encrypted source not found: {ENCRYPT_SOURCE}')
        print('')
        print('Please run the encryption script first:')
        print('  Windows: build-encode.bat')
        print('  Linux/Mac: bash build-encode.sh')
        print('')
        print('This will create encryptDist/desktop_client with encrypted code.')
        sys.exit(1)

    name, version = read_project_metadata(PROJECT_ROOT / 'setup.py')
    print(f'Building encrypted wheel: {name} v{version}')
    print(f'Source: {ENCRYPT_SOURCE}')
    print('')

    with tempfile.TemporaryDirectory(prefix='enc_wheel_') as tmpdir:
        staging_root = Path(tmpdir)
        staging_pkg_root = staging_root / 'desktop_client'
        staging_pkg_root.mkdir(parents=True, exist_ok=True)

        # 1) Copy encryptDist package (includes all pyarmor_runtime_000000)
        print('Copying encrypted source...')
        copy_tree_filtered(ENCRYPT_SOURCE, staging_pkg_root)
        
        # List all runtime directories found
        for runtime_dir in staging_pkg_root.rglob('pyarmor_runtime_000000'):
            rel = runtime_dir.relative_to(staging_pkg_root)
            print(f'  Found runtime: {rel}')
        
        # 2) Ensure a top-level pyarmor_runtime_000000 package exists (for imports like from pyarmor_runtime_000000 import)
        print('Ensuring top-level pyarmor_runtime_000000...')
        ensure_top_level_pyarmor_runtime(staging_root)
        
        if (staging_root / 'pyarmor_runtime_000000').exists():
            print('  [OK] Top-level runtime created')
        else:
            print('  [WARN] Top-level runtime NOT found - trying to create from subdirectory')
            # Try to use any runtime from subdirectory
            for runtime_dir in staging_pkg_root.rglob('pyarmor_runtime_000000'):
                if (staging_root / 'pyarmor_runtime_000000').exists():
                    break
                shutil.copytree(runtime_dir, staging_root / 'pyarmor_runtime_000000')
                print(f'  [OK] Copied from {runtime_dir.relative_to(staging_pkg_root)}')
                break

        # 3) Ensure runtime helper modules (e.g., limited_size_dict.py) from original source
        print('Adding runtime helper modules...')
        ensure_runtime_modules(staging_pkg_root)

        # 4) Write a minimal setup.py in staging
        print('Writing setup.py...')
        write_setup_py(staging_root, name, version)

        # 5) Build wheel and copy to project dist
        print('Building wheel package...')
        build_wheel(staging_root)

    print('Done.')


if __name__ == '__main__':
    main()


