#!/usr/bin/env bash
# Export the coke guide car and hood: one STL per part, in print orientation,
# and the preview pictures.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
OPENSCAD="${OPENSCAD:-/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD}"
SCAD="$HERE/coke_guide_car.scad"
OUT="${OUT:-$HERE/stl}"
mkdir -p "$OUT" "$HERE/preview"

for part in car body endplate wing leg truck; do
  "$OPENSCAD" -D "part=\"$part\"" -o "$OUT/coke_guide_$part.stl" "$SCAD"
done

python3 "$HERE/../../../archive/code/benchwork-tools/station_maps_3d/check_stl.py" "$OUT"/coke_guide_*.stl

"$OPENSCAD" -o "$HERE/preview/view_quench.png" --imgsize=1500,1000 --camera=10,40,5,68,0,205,430 "$SCAD"
"$OPENSCAD" -o "$HERE/preview/view_bare.png" -D show_kit=false --imgsize=1500,1000 --camera=0,40,5,60,0,150,330 "$SCAD"
"$OPENSCAD" -o "$HERE/preview/view_end.png" --imgsize=1500,1000 --camera=0,35,5,90,0,90,380 --projection=ortho "$SCAD"
"$OPENSCAD" -o "$HERE/preview/view_truck_under.png" -D 'part="truck"' --imgsize=1500,1000 --camera=0,0,0,125,0,25,0 --viewall --autocenter "$SCAD"
