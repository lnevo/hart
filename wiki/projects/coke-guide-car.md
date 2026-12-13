# Coke guide car and pushing hood

Status: future (2026-12-13: a plan, not started; picked up when the owner sends the measurements below)
Goal: A 3D-printed coke guide car with a pushing hood for the Shenango coke battery, since none is sold. The car rides N-scale track on the coke-side bench; the hood reaches over the quench track.

## Background (researched 2026-12-13, archive-researcher)

- **Earliest fit:** Davison Coke & Iron was still building its by-product ovens on Neville Island in January 1929 (Pittsburgh Press, 2 Jan 1929, p.44, read as a search snippet only). EPA says the ovens were "constructed around 1930". So a slot-oven battery fits from 1930 on; late 1929 is unproven. No ovens on the island before Davison were found. Before then American Steel & Wire ran only a blast furnace there and its coke came from elsewhere (source not found).
- **Batteries:** two batteries, numbered 1 and 4, ran in 1992 (40 CFR 63 Subpart L, Appendix A); Battery 4 is named in a 1984 EPA stack test. A new battery was built in 1983 (Post-Gazette, 5 Dec 1990, in the [plant history](../../www/library/neville-island-coke-cement-chemical-history.html)). At the January 2016 closing one 56-oven, four-meter battery ran. An EPA rule names Shenango Battery #1 with a pushing emission control hood (seen in a search summary, not read). Builder, oven counts before the end, and when Battery 4 closed: not found.
- **Unverified:** a search snippet credits a 2012 AIST battery roundup with a 56-oven Shenango battery "first operated in 1993", Koppers design. Do not use it until the roundup is read.
- **The kit's look:** a 4-meter battery with no emission controls reads as 1930s to 1960s. For the 1980s to 2016, add the hood, the long duct on its trestle and a baghouse with fan at one end.

## How the hood works (general, not Shenango-specific)

- The guide car runs on the bench rails against the oven doors. The hood sits over the quench track: built onto the guide car with an outer rail beyond the quench track (the usual US layout, and the one to model), or as a separate gantry car on its own wide rails.
- Each push: guide and hood line up on an oven, the door comes off, the pusher rams the coke through the guide into the quench car (about a minute; the rule asks 67 s under the hood), and the car runs out from under the open-ended hood to the quench tower. The hood never goes to the tower.
- The hood's neck joins a fixed duct the length of the battery, at dampered ports or a belt-sealed slot.

Sketches from 2026-12-13 (end view; top and side views) were scratch files, not kept; redraw from this page.

## Plan

| # | Step | Estimate | Done when |
|---|------|----------|-----------|
| 1 | Owner sends: printer (resin or filament), rolling or static, the kit's oven door spacing, bench height and width, the quench car's height and width (and its loco's, if it is pushed through) | owner | measurements on this page |
| 2 | Reference images in the background: patent drawings of guide cars and hoods (e.g. US4211608), photos from Clairton, Burns Harbor or SunCoke | 15-30 min | a reference sheet |
| 3 | Parametric CAD script, using the STL workflow in [`docs/benchwork/README.md`](../../docs/benchwork/README.md): guide car body on N-scale track, hood with its outer support, preview renders | 30-60 min | the owner approves the previews |
| 4 | Print and test-fit rounds | 10-15 min each, 2-3 rounds | it fits the kit and clears the quench car |

**Design rules:** the hood's inside clears the quench car (and its loco) by a few millimetres and its ends stay open; the outer support stays out of the quench track's clearance. Handrails, ladders and grating are styrene or brass wire, not printed. Hood support options, best first: an outer rail or channel with a small wheel or foot; a weighted cantilever; glued at one oven for a static scene.
