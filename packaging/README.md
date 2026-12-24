# Building the setup file

`build.sh DOWNLOADS OUTPUT` needs podman and a `DOWNLOADS` folder with:

| Name | What |
|---|---|
| `python.tar.gz` | [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) `cpython-3.12.16+20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz` |
| `pyside.whl` | `PySide6_Essentials-6.8.3-cp39-abi3-manylinux_2_28_x86_64.whl` from PyPI |
| `shiboken.whl` | `shiboken6-6.8.3-cp39-abi3-manylinux_2_28_x86_64.whl` from PyPI |
| `xlibs/` | From Debian 11, x86_64: libxcb-cursor, -icccm, -image, -keysyms, -randr, -render, -render-util, -shape, -shm, -util, -xinerama and -xkb, libxkbcommon and libxkbcommon-x11 |
| `xlic/` | The `copyright` file of each of those packages |

SHA-256:

```
482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad  python.tar.gz
fd57fa0c886ef99b3844173322c0023ec77cc946a0c9a0cdfbc2ac5c511053c1  pyside.whl
295a003466ca2cccf6660e2f2ceb5e6cef4af192a48a196a32d46b6f0c9ec5cb  shiboken.whl
```
