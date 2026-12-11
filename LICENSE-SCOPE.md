# Chi Rho Studio APP source license

The original Chi Rho Studio portions of the source listed below are licensed
under the Mozilla Public License, version 2.0 (`MPL-2.0`). See [LICENSE](LICENSE).

- `app.py`, `run.sh`, `run_windows.bat`, and `.github/workflows/*.yml`
- Python source in `chi_rho_studio/` and the code and manifests under
  `chi_rho_studio/component_packages/bundled/`
- HTML and JavaScript renderer source under `templates/`
- C++, header, CMake, Python, shell, and PowerShell source under
  `cef_custom_html_runtime/`
- Python build and development tools under `packaging/` and `tools/`, and
  Python, CommonJS, and C++ test source under `tests/`
- The Controller example's `index.html`, `controller.js`, `crs-scene.json`,
  and `tooltip.json` under `examples/controller-test/`
- `manifest.json`, `fragment.html`, and `style.css` in each of
  `docs/package_examples/double_border/` and `docs/package_examples/soft_clouds/`,
  including their copies in the corresponding Card and Background archives

The runnable examples carry a package-level `LICENSE.md` with their source.
Keep that notice with the source when sharing or repackaging an example.

The above license applies only to material Chi Rho Studio has the right to
license. The adapted CEF portions identified in the helper and CMake file carry
the BSD terms in [LICENSE-CEF.txt](cef_custom_html_runtime/LICENSE-CEF.txt).
In the Windows binary package, the CEF license is also available with the CEF
runtime through Help → Licenses & Notices. Bundled dependencies retain their
own terms and notices.

The [permissions for church materials](examples/MATERIALS-PERMISSIONS.md)
cover the visual designs of eligible built-in materials, the Double Border
and Soft Clouds examples, and marked DLC, as well as the blank hymn template
and sample sermon reference list. Under
those permissions, no OSHGP credit, copyright notice, or branding needs to
appear in presentations, livestreams, or recordings. Keep applicable
notices in redistributed source and packages. The source code implementing
a covered visual design remains subject to its source license.

Documentation, translations, artwork, the CRS name and logo, other examples,
test data, and imported or operator-created content are outside this source
license unless specifically listed above. Existing permissions for those
materials continue to apply.
