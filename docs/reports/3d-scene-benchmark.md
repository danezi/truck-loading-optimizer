# Speed of the 3D scene

Measured with `pnpm bench:scene` in `apps/web` for plan step P1.39 (NF-03), and again on
2026-12-18 for plan step P1.44 with the dock mode on the reference tablet profile (ADR-0044).

| | |
| --- | --- |
| Load | 500 units of ten lines on a semi-trailer with three axles |
| Computer | Laptop with integrated Intel Iris Xe graphics, Windows 11 |
| Browser | Chromium of Playwright, production build, frame limit of the screen off |
| Movement | The view is turned without pause for six seconds |

| Screen | Quality the scene settles at | Frames per second | Middle frame | 95 % of frames under |
| --- | --- | --- | --- | --- |
| 1440 x 900 | full | 85 | 11.7 ms | 13.2 ms |
| 1440 x 900, double pixel density | without ambient occlusion | 78 | 8.9 ms | 11.8 ms |
| 1180 x 820, double pixel density (size of a tablet) | full | 64 | 15.3 ms | 18.3 ms |

## Dock mode on the reference tablet profile (P1.44)

| | |
| --- | --- |
| Screen | 1180 x 820, double pixel density, touch (landscape tablet) |
| Processor | Slowed down four times from the start (Chrome DevTools throttling) |
| Movement | Dock mode, motion on, "Next" every 700 ms for twelve seconds |
| Target | 30 frames per second on average at the quality the picture settles on (NF-03) |

| Quality | Frames per second | Middle frame | 95 % of frames under |
| --- | --- | --- | --- |
| without ambient occlusion (settled after the first step) | 37 | 20.0 ms | 73.4 ms |
| all frames, first steps at full quality included | 31 | | |

- The target is met. Before the changes of P1.44 the same run gave 14 frames per second: every step
  compiled shaders again and the picture never lowered its quality, because it measured only while
  the view was turned (ADR-0044).
- The longest frames come with each new step, when the camera starts to move and the shadow is drawn
  again: one frame of about 73 ms per step, felt as a short hitch. It is an open risk for the
  Phase 1 gate.
- The frames are counted on the browser's animation ticks, each one waiting for the graphics card
  to finish. The scene draws only while something moves; ticks between two motions, if any, count
  too and lift the average a little.

- The target of 60 frames per second with 500 units on a mid-range laptop is met.
- On the screen with double pixel density the scene starts at 20 frames per second for about one
  second, then switches ambient occlusion off by itself.
- The tablet rows are an emulation on the laptop's graphics, not a tablet. Measuring on a real tablet
  of the loading bay is still open for the Phase 1 gate.
- The figures change with whatever else the computer does: with a busy browser beside it the first row
  fell to about 60 frames per second. Measure on a quiet machine and repeat once.
- The benchmark reads one pixel back after each frame, so that frames cannot queue up unseen. Real
  use is slightly faster.
