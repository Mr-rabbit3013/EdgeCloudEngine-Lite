#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
uiautomation 独立包 setup
从 desktop_client.drivers.automation_impl.uiautomation 提取出来作为独立包
"""
from setuptools import setup, find_packages
import os

# 读取 README
def read_readme():
    readme_path = os.path.join(os.path.dirname(__file__), 'README_UIAUTOMATION.md')
    if os.path.exists(readme_path):
        with open(readme_path, 'r', encoding='utf-8') as f:
            return f.read()
    return 'Python UI Automation Library for Windows'

setup(
    name='bee-uiautomation',
    version='1.0.0',
    description='UI Automation Library for Windows (extracted from desktop_client)',
    long_description=read_readme(),
    long_description_content_type='text/markdown',
    author='AutoBee Team',
    author_email='support@autobee.com',
    url='https://github.com/autobee/uiautomation',
    
    # 包配置
    packages=['bee_uiautomation', 'bee_uiautomation.bin'],
    package_dir={
        'bee_uiautomation': 'desktop_client/drivers/automation_impl/uiautomation',
    },
    package_data={
        'bee_uiautomation': ['bin/*.dll'],
    },
    include_package_data=True,
    
    # 依赖
    install_requires=[
        'comtypes>=1.1.0',
        'six>=1.10.0',
        'pycaw',
        'pywin32',
    ],
    
    # Python 版本要求
    python_requires='>=3.7',
    
    # 分类信息
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.7',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Operating System :: Microsoft :: Windows',
        'Topic :: Software Development :: Testing',
        'Topic :: Software Development :: Libraries :: Python Modules',
    ],
    
    # 关键词
    keywords='ui automation windows testing uiautomation',
    
    # License
    license='MIT',
    
    # Zip safe
    zip_safe=False,
)

