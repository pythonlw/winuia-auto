# -*- coding: utf-8 -*-
from pathlib import Path

from setuptools import find_packages, setup

try:
    from wheel.bdist_wheel import bdist_wheel as _bdist_wheel
except ImportError:
    _bdist_wheel = None

ROOT = Path(__file__).resolve().parent
README = ROOT / 'readme.md'
VERSION_FILE = ROOT / 'uiautomation' / 'version.py'


def read_version() -> str:
    namespace = {}
    exec(VERSION_FILE.read_text(encoding='utf-8'), namespace)
    return namespace['VERSION']

requires = [
    'comtypes>=1.2.1',
    'pywin32>=306; platform_system=="Windows"',
    'Pillow>=10.0.0',
    'numpy>=1.24.0',
    'opencv-python>=4.8.0',
    'pynput>=1.7.6',
]


if _bdist_wheel:
    class bdist_wheel(_bdist_wheel):
        def finalize_options(self):
            super().finalize_options()
            self.root_is_pure = False
else:
    bdist_wheel = None

cmdclass = {'bdist_wheel': bdist_wheel} if bdist_wheel else {}

setup(
    name='uiautomation_new',
    version=read_version(),
    description='Python UIAutomation for Windows',
    license='Apache-2.0',
    author='lw',
    author_email='',
    keywords='windows ui automation uiautomation inspect',
    url='https://github.com/pythonlw/Python-UIAutomation-for-Windows',
    platforms='Windows Only',
    packages=find_packages(),
    include_package_data=False,
    package_data={'uiautomation': ['py.typed', 'bin/*.dll']},
    scripts=['scripts/automation.py'],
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
    ],
    install_requires=requires,
    extras_require={
        # Retain the old extra names so existing install commands remain valid.
        # Their dependencies are now installed by default.
        'visual': [],
        'input-fallback': [],
        'ocr': ['rapidocr>=3.9.0', 'rapidfuzz>=3.0.0', 'onnxruntime>=1.28.0'],
        'dev': ['build>=1.2.0', 'rapidfuzz>=3.0.0', 'twine>=5.0.0', 'wheel>=0.42.0'],
    },
    cmdclass=cmdclass,
)
