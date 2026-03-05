#!/usr/bin/env python
# -*- coding: utf-8 -*-
from pathlib import Path
import shutil
import tempfile

from scripts.build_pyarmor_runtime_wheel import copy_tree_filtered, ENCRYPT_SOURCE

src = Path('encryptDist/desktop_client')
print(f'Source exists: {src.exists()}')

with tempfile.TemporaryDirectory() as tmpdir:
    dst = Path(tmpdir) / 'test'
    dst.mkdir()
    
    copy_tree_filtered(src, dst)
    
    for dir_name in ['clients', 'drivers', 'communications']:
        test_dir = dst / dir_name
        print(f'{dir_name} exists: {test_dir.exists()}')
        if test_dir.exists():
            files = list(test_dir.rglob('*.py'))
            print(f'  {len(files)} python files')
            if files:
                print(f'  First 5 files:')
                for f in files[:5]:
                    print(f'    {f.relative_to(dst)}')

