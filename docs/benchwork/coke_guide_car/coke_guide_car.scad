// Coke guide car and pushing hood, HO, for the Walthers coke oven.
//
// Shape and proportions follow the Koppers "Coke Guide Fume Hood" at Ford's
// Rouge A battery (EPA-650/2-74-076, 1974, Figs. 6-8). Sizes are fitted to the
// kit, not to the prototype. See README.md for sources and what is measured.
//
// Axes: x along the battery, y away from the oven face (0 = oven face),
// z up from the bench top (0 = bench surface). Ground is at z = -bench_h.
//
// The guide car rolls on N-gauge track laid on the bench; the hood's outer
// side rolls on a second N-gauge track on the ground beyond the quench track.
// Wheels are bought N-scale wheelsets (InterMountain 60050). Each axle point
// rides in a blind notch in the side of its pocket and a wire glued in a groove
// under the notch keeps the wheelset in when the car is lifted.
//
// Filament print, no supports. Every part is a flat plate, an upright block
// or an extrusion printed on end:
//   car       guide car, upright
//   body      hood centre section with the snorkel, on end
//   endplate  closes the centre section above the wings, flat (print 2)
//   wing      seal-plate section over the quench car, on end (print 2)
//   leg       outer support frame, flat
//   truck     outer truck, upright
//   ./docs/benchwork/coke_guide_car/build.sh

part = "all";  // all (assembled) | car | body | endplate | wing | leg | truck
show_kit = true;  // with part = "all": ghost the oven, bench, tracks, quench car and loco

/* [Kit: oven wall and bench] */
door_pitch = 11.9;   // measured by two modellers: 9.5 door + 2.4 rib
door_w = 9.5;        // measured, between the ribs
bench_w = 32;        // ESTIMATE: oven face to the bench edge
bench_h = 42;        // ESTIMATE: bench top above the quench track ground
guide_h = 38;        // ESTIMATE: top of the oven door above the bench

/* [Quench car and its locomotive] */
quench_w = 40;       // ESTIMATE: widest of car and loco
quench_top = 39;     // ESTIMATE: car top above the ground
loco_top = 52;       // ESTIMATE: loco top above the ground
bench_gap = 2;       // ESTIMATE: bench edge to the car side

/* [N-gauge track and wheelsets] */
track_h = 3.5;       // rail top above the surface the track lies on
wheel_d = 5.23;      // InterMountain 60050: 33 in wheel, 0.206 in
axle_len = 14.07;    // InterMountain 60050: 0.554 in axle
wheels_over = 11.4;  // ESTIMATE: across the outer faces of the two wheels
axle_slot = 1.2;     // width of the axle notch
cup_in = 0.9;        // how far each axle point reaches into the side of the pocket
axle_play = 0.3;     // end float of the axle, total
frame_t = 1.8;       // side of the pocket
keeper_d = 0.8;      // keeper wire, 0.032 in brass

/* [Print] */
wall = 1.6;          // four 0.4 mm lines
clear = 2.5;         // hood to quench car and loco
outer_gap = 8;       // car side to the hood's outer wall; keeps the outer track off the quench track
fit = 0.2;
peg_d = 2.0;

/* [Guide car] */
car_len = 44;
wheelbase = 30;
guide_in = door_w - 1.5;   // inside width of the guide

/* [Hood] */
wing_len = 24;       // each seal-plate section; body + 2 wings is about 8 doors
snorkel_top = 62;    // above the bench
snorkel_d = 16;      // depth of the snorkel, away from the oven
leg_t = 2.4;
truck_len = 40;

// ---- derived ----
$fn = 32;
eps = 0.01;
z_b = track_h + 1.0;                       // underside of the car
car_y0 = 1.5;
car_y1 = bench_w - 3.5;
y_c = (car_y0 + car_y1) / 2;               // bench track centre line
pocket_w = axle_len - 2 * cup_in + axle_play;  // between the sides of the pocket
house_w = pocket_w + 2 * frame_t;          // wheel housing, across the track
house_l = wheel_d + 1.6 + 2 * wall;        // along the track
house_h = wheel_d - 1.0 + 0.6 + 1.0;       // above the car underside
qt_y = bench_w + bench_gap + quench_w / 2; // quench track centre line
y_wing_in = bench_w - 0.5;                 // inner face of the wing's oven-side wall
y_out = qt_y + quench_w / 2 + outer_gap;   // inner face of the outer wall
z_under = loco_top - bench_h + clear;      // inside of the wing roof
z_bot = quench_top - bench_h - 6;          // bottom of the outer wall
z_roof = guide_h + 1.2 + 0.3;              // inside of the centre roof
body_len = car_len + 2 * wall + 2;         // centre section over the end plates
hood_len = body_len + 2 * wing_len;
ys0 = bench_w + 4;                         // snorkel, oven side
ys1 = ys0 + snorkel_d;
z_g = -bench_h;                            // ground
y_ot = y_out + wall + leg_t / 2;           // outer track centre line
z_truck_top = z_g + track_h + 1.0 + house_h;
z_leg_top = z_bot - wall + 10;

// Profiles are drawn in (y, z) and extruded along x.
module along_x(len) {
  rotate([90, 0, 90]) linear_extrude(len, center = true) children();
}

// ---- wheels ----
module housing_solid() {
  translate([-house_l / 2, -house_w / 2, 0]) cube([house_l, house_w, house_h]);
}

// Pocket, axle notches and keeper grooves, cut from the underside (z = 0).
module housing_cut() {
  well_l = wheel_d + 1.6;
  notch = cup_in + axle_play;              // blind: the outer skin hides the axle point
  axle_z = wheel_d / 2 - 1.0;              // axle centre above the underside
  translate([-well_l / 2, -pocket_w / 2, -eps]) cube([well_l, pocket_w, house_h - 1.0 + eps]);
  for (s = [0, 1]) mirror([0, s, 0]) {
    translate([-axle_slot / 2, pocket_w / 2 - eps, -eps]) cube([axle_slot, notch + eps, axle_z + eps]);
    translate([0, pocket_w / 2 - eps, axle_z]) rotate([-90, 0, 0]) cylinder(d = axle_slot, h = notch + eps);
    // keeper wire, under the axle point
    translate([-house_l / 2 - 3, pocket_w / 2, -eps])
      cube([house_l + 6, keeper_d + 0.2, keeper_d + 0.1 + eps]);
  }
}

// ---- guide car ----
module car() {
  top = guide_h - z_b;                     // car height above its underside
  w = car_y1 - car_y0;
  translate([0, 0, z_b]) {
    difference() {
      union() {
        // floor
        translate([-car_len / 2, car_y0, 0]) cube([car_len, w, 1.2]);
        for (s = [-1, 1]) translate([s * wheelbase / 2, y_c, 0]) housing_solid();
        // guide walls
        for (s = [-1, 1])
          translate([s * (guide_in / 2 + wall / 2) - wall / 2, car_y0, 0]) cube([wall, w, top]);
        // end frames, two windows each
        for (s = [-1, 1])
          translate([s * (car_len / 2 - wall / 2) - wall / 2, car_y0, 0])
            difference() {
              cube([wall, w, top]);
              for (k = [0, 1])
                translate([-eps, 3 + k * ((w - 6 - 2.4) / 2 + 2.4), 9])
                  cube([wall + 2 * eps, (w - 6 - 2.4) / 2, top - 9 - 4]);
            }
        // top plate and pegs for the hood
        translate([-car_len / 2, car_y0, top]) cube([car_len, w, 1.2]);
        for (s = [-1, 1])
          translate([s * 13, y_c, top + 1.2 - eps]) cylinder(d = peg_d, h = wall + 0.3);
      }
      for (s = [-1, 1]) translate([s * wheelbase / 2, y_c, 0]) housing_cut();
    }
  }
}

// ---- hood profiles ----
module body_gas() {
  polygon([
    [1, z_bot], [1, z_roof], [ys0, z_roof], [ys0, snorkel_top],
    [ys1 + 5, snorkel_top], [ys1 + 5, snorkel_top - 14], [ys1, snorkel_top - 19],
    [ys1, z_roof], [y_out, z_under + 6], [y_out, z_bot]
  ]);
}

module wing_gas() {
  polygon([
    [y_wing_in, z_bot], [y_wing_in, z_under + 3], [y_out, z_under], [y_out, z_bot]
  ]);
}

// Everything below the outer wall's bottom edge, inboard of that wall.
module below_cut() {
  translate([-50, -200]) square([50 + y_out, 200 + z_bot + eps]);
}

module body_profile() {
  difference() {
    offset(delta = wall) body_gas();
    body_gas();
    translate([-50, -200]) square([51, 400]);          // open against the oven
    below_cut();
  }
}

module wing_profile() {
  difference() {
    offset(delta = wall) wing_gas();
    wing_gas();
    below_cut();
    // the oven-side wall stops just above the bench
    translate([y_wing_in - wall - 1, -200]) square([wall + 1 + eps, 201]);
  }
}

module endplate_profile() {
  difference() {
    offset(delta = wall) body_gas();
    wing_gas();
    translate([-50, -200]) square([51, 400]);
    below_cut();
    // doorway at the guide car, so the car shows and the door machine can couple
    translate([1 - eps, -200]) square([y_wing_in - wall - 1.5 - 1, 200 + guide_h - 8]);
    // nothing below the bench top on the bench side
    translate([-50, -200]) square([50 + y_wing_in + eps, 201]);
  }
}

module body() {
  difference() {
    along_x(body_len - 2 * wall) body_profile();
    for (s = [-1, 1])
      translate([s * 13, y_c, z_roof - eps]) cylinder(d = peg_d + 2 * fit, h = wall + 1);
    // snorkel mouth, facing the fume main: two fume-main doors wide
    translate([-door_pitch, ys1 + 5 - eps, snorkel_top - 12.5]) cube([2 * door_pitch, wall + 1, 11]);
  }
}

module endplate() { along_x(wall) endplate_profile(); }
module wing() { along_x(wing_len) wing_profile(); }

// ---- outer support ----
module bar2d(a, b, t) {
  hull() { translate(a) circle(d = t); translate(b) circle(d = t); }
}

// Drawn in (x, z); glued to the outside of the outer wall.
module leg_profile() {
  half_top = hood_len / 2 - 3;
  half_bot = truck_len / 2 - 2;
  zt = z_leg_top; zm = z_bot - wall; zb = z_truck_top;
  // glue strip against the outer wall
  translate([-half_top, zm]) square([2 * half_top, zt - zm]);
  bar2d([-half_bot, zb + 1.5], [half_bot, zb + 1.5], 3);
  for (s = [-1, 1]) {
    bar2d([s * half_top, zm], [s * half_bot, zb + 1.5], 3);
    bar2d([s * half_bot, zb + 1.5], [0, zm], 2.4);
    bar2d([s * half_bot, zb + 1.5], [s * half_bot, zm], 2.4);
  }
}

module leg() {
  translate([0, y_out + wall + leg_t, 0]) rotate([90, 0, 0]) linear_extrude(leg_t) leg_profile();
}

module truck() {
  translate([0, y_ot, z_g + track_h + 1.0])
    difference() {
      union() {
        translate([-truck_len / 2, -house_w / 2, 0]) cube([truck_len, house_w, house_h]);
        // slot for the leg's bottom bar
        for (s = [-1, 1])
          translate([-truck_len / 2, s * (leg_t / 2 + fit + 0.8) - 0.8, house_h - eps])
            cube([truck_len, 1.6, 2.5]);
      }
      for (s = [-1, 1]) translate([s * wheelbase / 2, 0, 0]) housing_cut();
    }
}

// ---- the kit, for the picture only ----
module ghost() {
  L = hood_len + 60;
  color("firebrick", 0.5) translate([-L / 2, -14, z_g]) cube([L, 14, bench_h + guide_h + 12]);
  color("gray", 0.6) translate([-L / 2, 0, z_g]) cube([L, bench_w, bench_h - eps]);
  color("dimgray") for (yc = [[y_c, 0], [qt_y, z_g], [y_ot, z_g]], s = [-1, 1])
    translate([-L / 2, yc[0] + s * (yc[0] == qt_y ? 8.25 : 4.5) - 0.4, yc[1]]) cube([L, 0.8, track_h]);
  color("saddlebrown", 0.45) translate([-70, qt_y - quench_w / 2, z_g + track_h])
    cube([105, quench_w, quench_top - track_h]);
  color("goldenrod", 0.45) translate([38, qt_y - quench_w / 2 + 2, z_g + track_h])
    cube([34, quench_w - 4, loco_top - track_h]);
}

module wheels() {
  color("silver")
    for (p = [[y_c, track_h], [y_ot, z_g + track_h]], s = [-1, 1])
      translate([s * wheelbase / 2, p[0], p[1] + wheel_d / 2]) rotate([90, 0, 0]) {
        cylinder(d = 1.0, h = axle_len, center = true);
        for (t = [-1, 1]) translate([0, 0, t * (wheels_over / 2 - 0.9)]) cylinder(d = wheel_d, h = 1.8, center = true);
      }
}

module assembled() {
  color("black") car();
  color("slategray") body();
  color("lightslategray") for (s = [-1, 1]) translate([s * (body_len - wall) / 2, 0, 0]) endplate();
  color("slategray") for (s = [-1, 1]) translate([s * (body_len + wing_len) / 2, 0, 0]) wing();
  color("darkslategray") leg();
  color("black") truck();
  wheels();
}

assert(pocket_w > wheels_over + 0.6, "the wheels do not fit between the sides of the pocket");
assert(wheel_d / 2 - 1.0 - axle_slot / 2 > keeper_d + 0.2, "the keeper wire touches the axle");

// ---- output: single parts come out in print orientation ----
if (part == "all") { assembled(); if (show_kit) ghost(); }
else if (part == "car") car();
else if (part == "truck") truck();
else if (part == "body") rotate([0, -90, 0]) body();
else if (part == "wing") rotate([0, -90, 0]) wing();
else if (part == "endplate") rotate([0, -90, 0]) endplate();
else if (part == "leg") rotate([-90, 0, 0]) leg();
