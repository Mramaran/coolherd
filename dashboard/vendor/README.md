# Vendored browser MQTT client

The dashboard's only third-party file. It is committed so that the page works on a demo network with no internet.

| | |
|---|---|
| Package | `mqtt` on npm (MQTT.js) |
| Version | 5.17.0 (from the tarball's `package.json`) |
| Licence | MIT |
| File | `dist/mqtt.min.js` from the package: the minified browser bundle (IIFE), which the package README lists as `mqtt.min.js - iife format, minified` |
| Fetched | 8 December 2026, with `npm pack mqtt@5 --ignore-scripts`; nothing was installed and no package script ran |
| Checked | loading it defines a global `mqtt` with a `connect` function |

SHA-256, as printed by `sha256sum dashboard/vendor/mqtt.min.js`:

```
75edc7f9be6a86d5ed6e6dcb76037df682b289fa5db2cd2d927a61608f95b546  dashboard/vendor/mqtt.min.js
```

`host/tests/test_dashboard_files.py` checks that the committed file still has this checksum. To update it, repeat the steps above with the new version and change this file in the same commit.
