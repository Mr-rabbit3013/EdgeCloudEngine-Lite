#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Plain Python setup - 无加密打包
"""
from setuptools import setup, find_packages

setup(
    name='AutoBeeRobot',
    version='0.0.34',
    author='autobee',
    homepage="https://www.autobeeagent.com",
    author_email='autobee-server@autobeeagent.com',
    description='RPA Framework - Plain Python (No Encryption)',
    long_description='RPA Framework without encryption for Docker/VM environments',
    long_description_content_type='text/markdown',
    license='Apache License 2.0',
    url='https://www.autobeeagents.com',
    keywords=['automation', 'desktop', 'rpa'],
    
    # 包配置
    packages=find_packages(exclude=[
        'tests', 'build', 'dist', 
        'desktop_client_original', 'desktop_client_encrypted', 'desktop_client_backup',
        'auto_engine_uiautomation', 'auto_engine_uiautomation.*'
    ]),
    
    # 包含所有文件
    package_data={
        '': [
            '**/*.py', '**/*.pyc', '**/*.pyo',
            '**/*.so', '**/*.pyd', '**/*.dll', '**/*.dylib',
            'resources/*',
            'resources/**/*',
            'drivers/automation_impl/uiautomation/bin/*',
        ],
    },
    include_package_data=True,
    
    # 依赖
    install_requires=[
        'bee-uiautomation>=1.0.0',
    ],
    
    # Python 版本
    python_requires='>=3.6',
    
    # 分类
    classifiers=[
        'Programming Language :: Python :: 3.6',
        'Programming Language :: Python :: 3.7',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
    ],
    
    zip_safe=False,
)

