# -*- coding: utf-8 -*-
from pathlib import Path

from setuptools import find_packages, setup

try:
    from wheel.bdist_wheel import bdist_wheel as _bdist_wheel
except ImportError:
    _bdist_wheel = None

ROOT = Path(__file__).resolve().parent
README = ROOT / 'readme.md'
VERSION_FILE = ROOT / 'winuia' / 'version.py'


def read_version() -> str:
    namespace = {}
    exec(VERSION_FILE.read_text(encoding='utf-8'), namespace)
    return namespace['VERSION']

requires = [
    'comtypes>=1.2.1',
    'pywin32>=306; platform_system=="Windows"',
    'pynput>=1.7.6',
    # UIXPath and the element inspector import lxml at module import time.
    'lxml>=4.9.0',
]


if _bdist_wheel:
    class bdist_wheel(_bdist_wheel):
        def finalize_options(self):
            super().finalize_options()
            self.root_is_pure = False

        def get_tag(self):
            # The wheel is platform-specific only because it bundles native
            # UIAutomation DLLs; it contains no CPython ABI extensions.
            _, _, platform_tag = super().get_tag()
            return 'py3', 'none', platform_tag
else:
    bdist_wheel = None

cmdclass = {'bdist_wheel': bdist_wheel} if bdist_wheel else {}

setup(
    name='winuia-auto',
    version=read_version(),
    description='Python UIAutomation for Windows',
    license='Apache-2.0',
    author='lw',
    author_email='',
    keywords='windows ui automation winuia inspect',
    url='https://github.com/pythonlw/winuia-auto',
    platforms='Windows Only',
    packages=find_packages(),
    include_package_data=False,
    # Bundled Skills ship with the package; they are inert until deployed with
    # the "skills" extra / the winuia-skills command.
    package_data={'winuia': ['py.typed', 'bin/*.dll', 'skills/*/SKILL.md',
                             'skills/*/references/*.md']},
    entry_points={
        'console_scripts': [
            'winuia=winuia.cli:main',
            'winuia-skills=winuia.mcp.install_codex:main',
        ],
    },
    long_description=README.read_text(encoding='utf-8') if README.exists() else 'Python UIAutomation for Windows.',
    long_description_content_type='text/markdown',
    python_requires='>=3.8',
    zip_safe=False,
    classifiers=[
        "Development Status :: 4 - Beta",
        "Environment :: Win32 (MS Windows)",
        "Intended Audience :: Developers",
        "Operating System :: Microsoft :: Windows",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "Programming Language :: Python :: 3.15",
    ],
    install_requires=requires,
    extras_require={
        # Retain the old extra names so existing install commands remain valid.
        # Their dependencies are now installed by default.
        # Both mcp 1.x (FastMCP) and 2.x (MCPServer) are supported.
        'mcp': ['mcp>=1.9.0',],
        # The Skills are plain Markdown files that ship with every install and
        # are only deployed to an agent skill directory when you ask for them:
        #   pip install "winuia-auto[skills]" && winuia-skills
        'skills': [],
        'visual': ['Pillow>=12.0.0', 'numpy>=2.2.6',],
        'input-fallback': [],
        'ocr': ['rapidocr>=3.9.0', 'rapidfuzz>=3.0.0', 'onnxruntime>=1.23.2', 'opencv-python>=4.8.0',],
        'dev': ['build>=1.2.0', 'rapidfuzz>=3.0.0', 'twine>=5.0.0', 'wheel>=0.42.0'],
    },
    cmdclass=cmdclass,
)
