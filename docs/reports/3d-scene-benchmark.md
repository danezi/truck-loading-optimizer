# Speed of the 3D scene

Measured on 2026-12-18 for plan step P1.39 (NF-03) with `pnpm bench:scene` in `apps/web`.

| | |
| --- | --- |
| Load | 500 units of ten lines on a semi-trailer with three axles |
| Computer | Laptop with integrated Intel Iris Xe graphics, Windows 11 |
| Browser | Chromium of Playwright, production build, frame limit of the screen off |
| Movement | The view is turned without pause for six seconds |

| Screen | Quality the scene settles at | Frames per second | Middle frame | 95 % of frames under |
| --- | --- | --- | --- | --- |
| 1440 x 900 | full | 76 | 12.5 ms | 14.6 ms |
| 1440 x 900, double pixel density | without ambient occlusion | 85 | 8.9 ms | 11.9 ms |
| 1180 x 820, double pixel density (size of a tablet) | full | 46 | 20.8 ms | 24.2 ms |

- The target of 60 frames per second with 500 units on a mid-range laptop is met.
- On the screen with double pixel density the scene starts at 20 frames per second for about one
  second, then switches ambient occlusion off by itself.
- The last row is the screen size of a tablet on the laptop's graphics, not a tablet. Measuring on a
  real tablet of the loading bay is still open (target: 30 frames per second).
- The figures change with whatever else the computer does: with a busy browser beside it the first row
  fell to about 60 frames per second. Measure on a quiet machine and repeat once.
- The benchmark reads one pixel back after each frame, so that frames cannot queue up unseen. Real
  use is slightly faster.
