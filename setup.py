"""Compiles the limiter, a plugin that PipeWire loads rather than Python."""
import os
import subprocess

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py


class Build(build_py):
    def run(self):
        super().run()
        out = os.path.join(self.build_lib, "hyperx_ngenuity_linux", "limiter.so")
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-shared", "-fPIC", "-s", "-o", out,
                        "app/limiter.c", "-lm"], check=True)


class Wheel(bdist_wheel):
    def get_tag(self):
        platform = super().get_tag()[2]
        return "py3", "none", os.environ.get("WHEEL_PLATFORM", platform)


class Binary(Distribution):
    def has_ext_modules(self):
        return True


setup(cmdclass={"build_py": Build, "bdist_wheel": Wheel}, distclass=Binary)
