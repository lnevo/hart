# Coke guide car and pushing hood

An HO coke guide car with a pushing hood for the Shenango battery (Walthers coke oven kit). It is printed in filament and it rolls: the guide car on N-gauge track laid on the coke-side bench, the hood's outer side on a second N-gauge track on the ground beyond the quench track.

State: first draft, checked in software only. The owner has not approved the previews and nothing is printed.

```bash
./docs/benchwork/coke_guide_car/build.sh   # writes stl/coke_guide_*.stl and preview/*.png
```

Previews: [from the quench side](preview/view_quench.png), [without the kit](preview/view_bare.png), [end view](preview/view_end.png), [the truck from below](preview/view_truck_under.png).

## Parts

Six STLs, eight pieces, no supports. Each comes out of `build.sh` already in print orientation.

| Part | Prints | How |
|------|--------|-----|
| `car` | 1 | Upright. The guide runs through the middle; pegs on top locate the hood |
| `body` | 1 | On end. Hood centre section with the snorkel that meets the fume main |
| `endplate` | 2 | Flat. Closes the centre section above the wings |
| `wing` | 2 | On end. The seal-plate sections over the quench car |
| `leg` | 1 | Flat. Outer support frame, glued to the outside of the outer wall |
| `truck` | 1 | Upright. Outer truck; the leg's bottom bar sits in its slot |

## Wheels

Four InterMountain 60050 wheelsets (N scale, 33 in, nickel silver plated brass, 0.554 in axle; a pack holds 12), two under the car and two under the truck. Part 60053 is the 0.537 in axle for Micro-Trains trucks and is too short here.

There are no separate trucks and nothing swivels. Each wheelset sits in a pocket in the underside:

1. Turn the part over and lower a wheelset into its pocket. Each axle point goes down a notch in the side of the pocket and stops at the notch's round top, which is the bearing.
2. Lay a piece of 0.8 mm (0.032 in) brass wire in the groove that crosses under each notch and fix it with a drop of glue at its ends, away from the axle. The wire keeps the wheelset in when the car is lifted.

Eight wires, each about 14 mm long; the groove runs 3 mm past the pocket at each end to seat them. Test the roll before gluing; if an axle binds, open the notch with a 1.2 mm drill.

Handrails, ladders and grating are styrene or brass wire, not printed.

## Sizes

Everything to confirm is at the top of `coke_guide_car.scad`.

| Item | Value | Status |
|------|-------|--------|
| Oven door pitch | 11.9 mm (9.5 door, 2.4 rib) | Measured on the kit by two modellers (STEEL group on groups.io, messages 1443 and 1446, January 2021) |
| One wall piece, 18 doors | 216.5 mm | As above |
| Bench width, oven face to edge | 32 mm | Estimate |
| Bench height above the quench track | 42 mm | Estimate |
| Oven door top above the bench | 38 mm | Estimate |
| Quench car and loco width | 40 mm | Estimate |
| Quench car top, loco top above the ground | 39 mm, 52 mm | Estimate |
| Hood to car and loco | 2.5 mm | Design choice |
| Walls | 1.6 mm | Four lines of a 0.4 mm nozzle |
| Axle length, wheel diameter | 14.07 mm, 5.23 mm | InterMountain's published figures for 60050 (0.554 in, 0.206 in) |
| Across the two wheels | 11.4 mm | Estimate; the pocket is 12.6 mm |
| Axle notch | 1.2 mm wide, 1.2 mm deep into the side | Design choice; the axle's own diameter is not published |

The owner ruled on 2026-12-26 that the kit and quench car measurements are not needed up front. The estimates are placeholders; the first test fit corrects them.

## Prototype

The shape follows the Koppers "Coke Guide Fume Hood" put on the 45-oven A battery at Ford's Rouge plant in 1972: *Coke Oven Smokeless Pushing System Design Manual*, EPA-650/2-74-076, September 1974 (NEPIS document 9101MV0F), kept here as [`EPA-650-2-74-076_smokeless_pushing_design_manual.pdf`](EPA-650-2-74-076_smokeless_pushing_design_manual.pdf). It is a US government report and a scan with no text layer. Figures 6 to 8 and 10 carry the dimensions. It is Ford's battery, not Shenango's; Shenango's hood is not documented here.

| Item | Prototype | HO (1:87.1) |
|------|-----------|-------------|
| Oven spacing | 3 ft 9¾ in | 13.3 mm |
| Hood body along the battery | about 10 ft | 35 mm |
| Hood with both seal plates | 30 ft | 105 mm |
| Hood, overall across | 20 ft 2¾ in | 70.8 mm |
| Clearance to the quench car, plates raised and lowered | 7 in, 2 in | 2.0 mm, 0.6 mm |
| Quench car inside the end plates | 40 ft 0¼ in | 140 mm |
| Quench car width | 11 ft 4 in | 39.7 mm |
| Quench locomotive length | 23 ft 9 in | 83 mm |
| Fume main inside diameter | 66 in | 19.2 mm |
| Fume main above the quench track | about 33 ft | 115 mm |
| Fume main door | 4 ft 5 in by 2 ft 8 in | 15.5 by 9.3 mm |

The kit's door pitch is about 89% of the Ford spacing at HO, so the model is sized to the kit and takes only its proportions from the drawings.

How it differs from the prototype:

- The outer side rides a track on the ground. At Ford it rode an elevated third rail hung from the fume main truss.
- The hood is fixed to the car with pegs. At Ford it sat on pivot bearings.
- The seal plates do not move.
- The fume main, its truss and the scrubber are not modelled.

Carsten Lundsten sold an HO door and guide car for the Walthers oven through Shapeways from 2021; it is no longer for sale (owner, 2026-12-26). Battery dates and how the hood works are on the [project page](../../../archive/history/wiki/projects/coke-guide-car.md).
