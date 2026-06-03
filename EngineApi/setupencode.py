# -*- coding:utf-8 -*-
from setuptools import setup, find_packages

setup(
    name='engine_api',
    version='0.0.34',
    author='autoengine',
    author_email='autoengine-server@autoengineagent.com',
    description='RPA Framework',
    long_description='RPA Framework',
    long_description_content_type='text/markdown',
    license='Apache License 2.0',
    url='https://www.autoengineagents.com',
    project_urls={
        "Homepage": "https://www.autoengineagent.com",
    },
    keywords=['automation', 'android', 'rpa'],
    packages=find_packages(exclude=['build', 'dist']),
    package_data={
        '': ["**/*.py", "**/*.pyc"],
    },
    include_package_data=True,
    python_requires='>=3.6',
    classifiers=[
        'Programming Language :: Python :: 3.6',
        'Programming Language :: Python :: 3.7',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
    ],
    install_requires=[],
    zip_safe=False,
)
