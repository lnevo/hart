# Panel build history (USS CTC, CATS, Layout Editor)

Index of the dated screenshots kept to show how the USS CTC, CATS and Layout Editor panels grew, used for the evolution videos.

Chronological screenshots captured while building the **Panel** USS machine
(`jmri/layouts/hart/parked/ctc/GUIObjects.xml`, 15 columns). Used for the stop-motion
evolution video and [`HOW_WE_BUILT_CTC.md`](../../../archive/history/docs/ctc/HOW_WE_BUILT_CTC.md).

| Order | File | Stage |
|------:|------|-------|
| 1 | `66e68918-4180-46f9-938b-cc55f4fa56a2.png` | Pilot — Brick + Plane (3 columns) |
| 2 | `Screenshot 2026-08-19 at 5.44.55 PM.png` | Wireframe track + lever machine |
| 3 | `Screenshot 2026-08-19 at 8.37.11 PM.png` | Station labels |
| 4 | `Screenshot 2026-08-19 at 8.44.31 PM.png` | Main West / South Yard routing |
| 5 | `Screenshot 2026-08-19 at 9.36.05 PM.png` | Engine Terminal + yard ladders |
| 6 | `Screenshot 2026-08-19 at 9.48.51 PM.png` | West Yard W-1 / W-2 stubs |
| 7 | `Screenshot 2026-08-19 at 10.06.35 PM.png` | Full plant geometry |
| 8 | `Screenshot 2026-08-19 at 10.41.20 PM.png` | Engine House + McKees stubs |
| 9 | `Screenshot 2026-08-19 at 11.33.05 PM.png` | Title banner + live lever art |
| 10 | `Screenshot 2026-08-19 at 11.35.49 PM.png` | Connected — occupancy + aspects |
| 11 | `Screenshot 2026-08-20 at 1.34.22 AM.png` | HART RAILROAD — NEVILLE ISLAND |
| 12 | `Screenshot 2026-08-20 at 7.42.19 AM.png` | Running: lamps lit on the levers |
| 13 | `Screenshot 2026-08-23 at 8.52.10 PM.png` | Redrawn by the generator; ? until JMRI reports |
| 14 | `Screenshot 2026-08-27 at 5.22.14 PM.png` | Straight mains, OS track names, 20 columns |
| 15 | `Screenshot 2026-09-28 at 4.37.37 PM.png` | Public names: Track S-1, Track EH-1, Track K-1 |
| 16 | `uss_ctc_20261111_panelpro.png` | Princess mains redrawn from the CATS desk; every signal icon in view |

Frame 16 was painted by PanelPro on the Pi through `jmri_cmd_watcher`, with the USS CTC runtime turned on so the lever lamps report (the levers read ? while it is off). Frames 12 to 16 show a wider machine, so the CTC film (`tools/ctc_history/film_ctc.py`) crops them with fixed boxes (`EXPLICIT_CROPS`) instead of the fixed-width alignment.

The films are not run or added to unless the owner asks for a refresh.

All four site films run at one pace: 0.4 s a version and the last frame held 2 s, set in `tools/hartlib/src/hartlib/film_pace.py` (`STEP_S`, `FINAL_HOLD_S`), so a film grows as versions are added. The CTC film's GIF is a local file the site does not use; it samples at 5 fps so every 0.4 s version shows.

Stop-motion outputs (`CTC_Panel_Evolution.gif`, `.mp4`, `CTC_Evolution_crops/`) are
generated locally and gitignored; the copies the site uses live in `www/assets/behind/panel-evolution/`. Regenerate:

```bash
python3 tools/ctc_history/films.py ctc    # CTC_Panel_Evolution.mp4 and .gif
python3 tools/ctc_history/films.py cats   # CATS_Panel_Evolution.mp4 and cats-poster.jpg
python3 tools/ctc_history/films.py le     # LE_Panel_Evolution.mp4 and le-poster.jpg
```

The CATS panel film comes from dated screenshots in `media/screenshots/` (gitignored,
from 8 Aug 2026); `films.py cats` crops each to the panel and builds
`CATS_Panel_Evolution.mp4`. Override the source folder with `HART_SCREENSHOTS`.

The CATS film gained `cats_dispatcher_20260826_123325.png` (routes lined in green), copied from the Desktop into `media/screenshots/` on 2026-11-09.

The CATS and Layout Editor films gained five versions each on 2026-12-30 (18, 19, 21 November, 28 and 30 December): the `tables.xml` and `HART_ABS.xml` of commits `4da41f5bf`, `b112f488f`, `c45daf8c5`, `bc7f7ba2f` and `ea9a2e1d7`, painted by PanelPro and CATS in the sandbox (`tools/hosts/sandbox/README.md`). They are not captures from those days, and the signals show the sandbox's aspects. The CATS pictures are `cats_dispatcher_<date>_generated.png` in `media/screenshots/`.

The Layout Editor panel film uses the eleven `le_panel_*.png` pictures in this folder (20 May, 7 June, 20 August and 31 August 2026, copied from the Desktop on 2026-11-09, then the hand-drawn panel of 15 November, the generated one of 16 November and the five above). `films.py le` builds `LE_Panel_Evolution.mp4` and `le-poster.jpg`. The site copies of all three films and their posters live in `www/assets/behind/panel-evolution/`. The schematic film is not made here: `python3 jmri/build/schematic/evolution.py --site` makes `schematic-evolution.mp4` (0.4 s a version, the last held 2 s) and `schematic-poster.jpg` from the committed drawings and sets the version count on the page; `evolution.py --check` says when the page is behind.
