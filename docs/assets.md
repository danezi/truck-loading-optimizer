# Assets and their licences

CLAUDE.md section 8c allows only free (CC0, OFL, permissive) or self-made assets. Each asset
shipped with the web app is listed here with its licence.

| Asset | Used for | Source | Licence |
| --- | --- | --- | --- |
| Inter (variable font) | Interface text, tabular figures | `@fontsource-variable/inter` (npm), by Rasmus Andersson | SIL Open Font License 1.1 |
| Lucide icons | Interface icons | `lucide-react` (npm) | ISC |
| Cardboard, wood, film and other surfaces, stop numbers, vehicles | 3D scene | Drawn by our own code (`apps/web/src/features/plan/scene/`) | Own work |
| App icons (`apps/web/public/icons/`) | Installed app, browser tab | Drawn by `tools/web/pwa_icons.py` | Own work |
| Screenshots (`docs/user-guide/img/`) | User guides | Copies of the visual snapshots in `apps/web/e2e/snapshots/` | Own work |

Fonts and icons are bundled with the app at build time: no request goes to a font or icon
service, so no user data leaves the browser for them (privacy by design).

The 3D scene loads no pictures, models or light maps. Its light is built from a few bright areas in
code. The libraries that draw it are shipped with the app:

| Library | Used for | Licence |
| --- | --- | --- |
| `three` | 3D drawing | MIT |
| `@react-three/fiber`, `@react-three/drei`, `@react-three/postprocessing` | three.js in React, camera, light | MIT |
| `camera-controls` (through drei) | Turning and zooming | MIT |
| `postprocessing` | Effects after drawing | Zlib |
| `n8ao` | Ambient occlusion | ISC |

## Used only by the visual directions

The mock-ups of [the three visual directions](design/index.md) use these on top. They are
development dependencies and are not shipped with the app. Textures in the pictures are drawn by
our own code; the room light of direction C is the `RoomEnvironment` that comes with three.js.

| Asset | Used for | Source | Licence |
| --- | --- | --- | --- |
| IBM Plex Sans, IBM Plex Sans Condensed | Direction A | `@fontsource-variable/ibm-plex-sans`, `@fontsource/ibm-plex-sans-condensed` (npm), by IBM | SIL Open Font License 1.1 |
| Barlow, Barlow Semi Condensed | Direction B | `@fontsource/barlow`, `@fontsource/barlow-semi-condensed` (npm), by Jeremy Tribby | SIL Open Font License 1.1 |
