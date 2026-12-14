# Assets and their licences

CLAUDE.md section 8c allows only free (CC0, OFL, permissive) or self-made assets. Each asset
shipped with the web app is listed here with its licence.

| Asset | Used for | Source | Licence |
| --- | --- | --- | --- |
| Inter (variable font) | Interface text, tabular figures | `@fontsource-variable/inter` (npm), by Rasmus Andersson | SIL Open Font License 1.1 |
| Lucide icons | Interface icons | `lucide-react` (npm) | ISC |

Fonts and icons are bundled with the app at build time: no request goes to a font or icon
service, so no user data leaves the browser for them (privacy by design).
