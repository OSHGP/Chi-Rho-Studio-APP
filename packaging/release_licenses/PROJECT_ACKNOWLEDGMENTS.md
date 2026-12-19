# Chi Rho Studio software acknowledgments

Chi Rho Studio's own license and scope are in `LICENSE` and `LICENSE-SCOPE.md`.
The CEF helper attribution is in `cef_custom_html_runtime/LICENSE-CEF.txt`.

The shared original documents in this directory are available in every CRS
build, independent of platform. They acknowledge Qt, FFmpeg, OpenSSL,
Chromium, CPython and its incorporated components, Mesa/LLVM, DirectX
Shader Compiler, QRCode, PyInstaller, and Inno Setup. Some are relevant only
to particular platforms or build tools. Their presence here does not mean
every component is installed on this machine.

The following additional original documents are pinned to the versions used
for the Windows release build and are also included for reference on Linux:

- CPython 3.12.10: [LICENSE](https://github.com/python/cpython/blob/v3.12.10/LICENSE).
- QRCode 8.2: [LICENSE](https://github.com/lincolnloop/python-qrcode/blob/v8.2/LICENSE).
- PyInstaller 6.22.3: [COPYING.txt](https://github.com/pyinstaller/pyinstaller/blob/v6.22.3/COPYING.txt),
  including its bootloader exception. PyInstaller is a packaging tool; its
  bootloader and bundled components are relevant to the frozen application.
- Inno Setup 7.1.1: [license.txt](https://github.com/jrsoftware/issrc/blob/is-7_1_1/license.txt).

The Windows portable builder also collects available version-matched Python
and distribution license files under `third_party_licenses/`; its collection
index reports gaps. The Windows `THIRD_PARTY_NOTICES.md`, runtime manifest,
package manifest and `SOURCE_AND_REPLACEMENT.md` describe that particular
portable candidate. Review its actual distributed binaries and complete the
open release rights and attribution review before publication. The shared
collection supplements, rather than replaces, build-specific documentation.

## Windows installer packaging

The Chi Rho Studio Windows installer is created using [Inno Setup](https://jrsoftware.org/isinfo.php)
by Jordan Russell and Martijn Laan. Inno Setup 7.1.1 is a Windows packaging tool,
not a dependency of the running CRS application. The installer release carries
its own version-matched Inno Setup notice and license in addition to the
application payload's existing notices.

Open file and Open folder provide access to the original documents. This
acknowledgment is explanatory; it does not replace or alter their license text.
