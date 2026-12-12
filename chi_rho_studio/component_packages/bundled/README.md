# Bundled scene components

Official backgrounds and cards shipped with Chi Rho Studio live here. Each component has a normal `manifest.json`. Components marked `native_renderer: true` are implemented by the standard renderer and therefore do not need a separate stylesheet. Bundled packages may also provide the same CSS, fragment, script, preview, and asset files supported by installed packages.


Stars is the first bundled Background using ordinary `style.css` and `script.js` assets rather than a renderer-native appearance branch.

Soft Gradient keeps the stable `soft_glass` ID and existing native-renderer
appearance. Frosted Glass (`cards/frosted_glass`) is a separate CSS-only bundled
Card and an example of the normal component asset loader.
