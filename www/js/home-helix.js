// The helix on the home page, drawn live so that it turns about its upright axis as the page scrolls. It is the
// drawing in scripts/home_art/helix.svg, from the same geometry, and it covers that picture while it runs. Without
// this script, or with reduced motion, the picture stays.
(function () {
  var scene = document.querySelector(".layer-helix .layer-scene");
  var canvas = document.createElement("canvas");
  var ctx = scene && canvas.getContext("2d");
  if (!ctx || !window.Path2D || !window.DOMMatrix) return;

  var PI = Math.PI;
  var SWING = 22; // degrees of turn from level to the edge of the window; under 22.5, or the frame's hidden sides show
  var TILT = 0.365; // a circle on the floor, as seen: its height over its width
  var DROP = 38; // the track's fall in half a turn
  var END = 6.5; // the track runs from half turn -0.5, where the straight joins, to this one
  var BOX = { x: -80, y: -60, w: 980, h: 740 }; // the canvas on the picture's 900 by 680; room for the straight
  var turn = 0;

  var GRADIENTS = {
    pine: "ebdbbd d2bc9e dbcaab c4b195 bea688",
    stud: "977653 e5cda8 c7ae8c d2b998 b39978",
    side: "927960 80684f 705840",
    edge: "80684e c5af93 a99074 847863 ceba9b 695744",
    bed: "cfc4ac e3d7be c4b69e 958b7a b7aa96",
    top: "eee4cf f4e7ce e4d8bb b3ab97 d8cdb3",
    steel: "525857 c0c5be 777c79 959d95 404a4b",
    bright: "ffffff e6e6d5 889595 fffde9 9da49e",
    rail: "42413d 282927 665f53 282e2f",
    black: "222c2f 495453 111d21",
    dust: "3e373500 4e3f301a 33383391",
    occlusion: "19232614 19232670 19232675 19232682 1923261f",
  };
  function stops(gradient, colors) {
    colors.split(" ").forEach(function (color, i, all) {
      gradient.addColorStop(i / (all.length - 1), "#" + color);
    });
    return gradient;
  }

  // A shape is a path and its box, which its gradient spans.
  function shape(points, open) {
    var s = { path: new Path2D(), x0: Infinity, x1: -Infinity, y0: Infinity, y1: -Infinity };
    points.forEach(function (p, i) {
      s.path[i ? "lineTo" : "moveTo"](p[0], p[1]);
      s.x0 = Math.min(s.x0, p[0]);
      s.x1 = Math.max(s.x1, p[0]);
      s.y0 = Math.min(s.y0, p[1]);
      s.y1 = Math.max(s.y1, p[1]);
    });
    if (!open) s.path.closePath();
    return s;
  }
  function box(x, y, w, h) {
    return shape([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]);
  }
  function paint(s, color) {
    if (typeof color !== "string") return color;
    if (!GRADIENTS[color]) return "#" + color;
    var down = color === "dust";
    return stops(ctx.createLinearGradient(s.x0, s.y0, down ? s.x0 : s.x1, down ? s.y1 : s.y0), GRADIENTS[color]);
  }
  function fill(s, color, alpha) {
    ctx.globalAlpha = alpha === undefined ? 1 : alpha;
    ctx.fillStyle = paint(s, color);
    ctx.fill(s.path);
  }
  function stroke(s, color, width, alpha) {
    ctx.globalAlpha = alpha === undefined ? 1 : alpha;
    ctx.strokeStyle = paint(s, color);
    ctx.lineWidth = width;
    ctx.stroke(s.path);
  }
  function glow(x, y, rx, ry, colors, middle) {
    var g = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    colors.forEach(function (color, i) {
      g.addColorStop(i === 1 && middle ? middle : i / (colors.length - 1), "#" + color);
    });
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(rx, ry);
    ctx.globalAlpha = 1;
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, 1, 0, 2 * PI);
    ctx.fill();
    ctx.restore();
  }

  // Wood grain and sawdust, drawn once on small tiles.
  var seed = 71;
  function random(lo, hi) {
    seed = (seed * 16807) % 2147483647;
    return lo + ((hi - lo) * seed) / 2147483647;
  }
  function tile(w, h, draw) {
    var t = document.createElement("canvas");
    t.width = w * 2;
    t.height = h * 2;
    var g = t.getContext("2d");
    g.scale(2, 2);
    draw(g);
    return ctx.createPattern(t, "repeat");
  }
  var grain = tile(93, 141, function (g) {
    for (var i = 0; i < 39; i++) {
      g.globalAlpha = random(0.11, 0.33);
      g.fillStyle = ["#6a4624", "#936947", "#fff5da"][Math.floor(random(0, 3))];
      var bend = random(-3, 3);
      var back = random(-5, 4);
      var x = random(0, 93);
      var y = random(0, 141);
      g.fill(new Path2D("M" + x + " " + y + "q" + bend + " 23 0 62q" + back + "-23 0-62Z"));
    }
    [[10, 63, 3, 10, "#795338", 0.25], [10, 64, 2, 6, "#725333", 0.46], [9, 63, 1, 4, "#4e3728", 0.55]].forEach(
      function (k) {
        g.globalAlpha = k[5];
        g.fillStyle = k[4];
        g.beginPath();
        g.ellipse(k[0], k[1], k[2], k[3], 0, 0, 2 * PI);
        g.fill();
      },
    );
    g.globalAlpha = 0.32;
    g.strokeStyle = "#835539";
    g.lineWidth = 0.8;
    g.stroke(new Path2D("M6 29Q7 44 5 59T5 97M13 45Q18 69 13 76T11 103"));
  });
  // The pattern laid along a board, or turned with the floor.
  function lay(matrix) {
    grain.setTransform(matrix.scale(0.5));
    return grain;
  }

  // A point at a radius and a half turn of the track, as seen.
  function at(radius, v, dy, along) {
    var t = v * PI + turn;
    var x = radius * Math.cos(t) - (along || 0) * Math.sin(t);
    var y = radius * Math.sin(t) + (along || 0) * Math.cos(t);
    return [450 + x, 190 + DROP * v + y * TILT + (dy || 0)];
  }
  // A point on the straight that leads off the top, by its distance from the curve.
  function straight(radius, far, dy) {
    var x = -far * Math.cos(turn) + radius * Math.sin(turn);
    var y = -far * Math.sin(turn) - radius * Math.cos(turn);
    return [450 + x, 190 - DROP / 2 - far * 0.052 + y * TILT + (dy || 0)];
  }

  // One half turn as seen, from `from` to `to`, with the straight on the first.
  function track(from, to, shade) {
    var shift = turn / PI;
    var lo = Math.max(-0.5, from - shift);
    var hi = Math.min(END, to - shift);
    var lead = lo === -0.5;
    if (hi <= lo) return;
    function curve(radius, dy) {
      var points = lead ? [straight(radius, 422, dy)] : [];
      var n = Math.ceil((hi - lo) * 36);
      for (var i = 0; i <= n; i++) points.push(at(radius, lo + ((hi - lo) * i) / n, dy));
      return points;
    }
    function band(inner, outer, dy) {
      return shape(curve(outer, dy).concat(curve(inner, dy).reverse()));
    }
    [[10, "6c5845"], [8, "edge"], [6, "8e7a62"], [5, "edge"], [3, "72604d"], [2, "edge"]].forEach(function (ply) {
      fill(band(299, 381, ply[0]), ply[1]);
    });
    var deck = band(299, 381);
    fill(deck, shade ? "bed" : "top");
    var floor = new DOMMatrix()
      .translate(450, 190)
      .scale(1, TILT)
      .rotate((turn * 180) / PI)
      .scale(1, 1 / TILT)
      .translate(-450, -190)
      .rotate(90);
    fill(deck, lay(floor), 0.48);
    [381, 299].forEach(function (radius) {
      stroke(shape(curve(radius), true), "fff4d9", 1, 0.83);
    });
    [321, 359].forEach(function (radius) {
      fill(band(radius - 16, radius + 16), "776955", 0.63);
      fill(band(radius - 15, radius + 15, -1), "978572");
      if (lead) {
        var sleepers = new Path2D();
        for (var far = 2; far < 421; far += 6) {
          var a = straight(radius - 14, far, -2);
          var b = straight(radius + 14, far, -2);
          sleepers.moveTo(a[0], a[1]);
          sleepers.lineTo(b[0], b[1]);
        }
        stroke({ path: sleepers }, "493e35", 3.1);
      }
      // The ties keep their places on the track, whichever half turn they are seen in.
      var step = 6 / (PI * radius);
      ["4a4035", "554438", "655346"].forEach(function (color, k) {
        var ties = new Path2D();
        for (var i = Math.ceil((lo + 0.5) / step); i * step - 0.5 < hi; i++) {
          if (i % 3 !== k) continue;
          var v = i * step - 0.5;
          [[-14, 0], [14, 0], [14, 3], [-14, 3]].forEach(function (c, n) {
            var p = at(radius + c[0], v, -2, c[1]);
            ties[n ? "lineTo" : "moveTo"](p[0], p[1]);
          });
          ties.closePath();
        }
        fill({ path: ties }, color);
      });
      [radius - 8, radius + 8].forEach(function (rail) {
        stroke(shape(curve(rail, -2), true), "312f2b", 3.6);
        stroke(shape(curve(rail, -3.4), true), "rail", 2.2);
        stroke(shape(curve(rail, -4.3), true), "bright", 0.96, 0.91);
      });
    });
    for (var j = Math.ceil(lo * 4); j < hi * 4; j++) {
      if (j <= -2) continue;
      [[299, 305], [375, 381], [338, 342]].forEach(function (seam) {
        stroke(shape([at(seam[0], j / 4), at(seam[1], j / 4)], true), "5d5243", 1.2);
      });
    }
    if (shade) fill(deck, shade);
  }

  function dot(x, y, radius, color) {
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#" + color;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * PI);
    ctx.fill();
  }
  function foot(j) {
    return [450 + 260 * Math.cos((j * PI) / 4 + turn), 180 + 95 * Math.sin((j * PI) / 4 + turn)];
  }
  var flank = shape([[9, 0], [21, 0], [21, 277], [9, 282]]);
  var shoe = shape([[-16, 276], [10, 276], [22, 271], [22, 280], [10, 286], [-16, 286]]);
  function post(j, near) {
    var p = foot(j);
    ctx.save();
    ctx.translate(p[0], p[1]);
    var face = box(-15, 0, 24, 282);
    var wood = lay(new DOMMatrix());
    fill(face, "stud");
    fill(face, wood);
    fill(flank, "side");
    fill(flank, wood, 0.69);
    fill(box(-15, 0, 1.6, 282), "e8dcbf");
    fill(face, "dust", 0.6);
    fill(box(-15, 0, 24, 23), "282e2e", 0.36);
    fill(shoe, "black");
    fill(box(-9, 16, 12, 251), "steel");
    fill(box(-8, 16, 1, 249), "e0e3d7");
    for (var y = 25; y < 266; y += 14) {
      dot(-3, y, 2, "293031");
      fill(box(-5, y + 1.5, 4, 0.9), "c8cec3");
    }
    for (y = 25; y < 266; y += 70) {
      [[-3, y], [15, y - 2]].forEach(function (b) {
        dot(b[0] + 1, b[1] + 1, 3.3, "453d36ab");
        dot(b[0], b[1], 3, "a3a8a1");
        dot(b[0], b[1], 1.6, "30393b");
      });
    }
    if (!near) fill(box(-15, 0, 36, 276), "213133", 0.16);
    ctx.restore();
  }
  function arms(j) {
    var p = foot(j);
    var t = (j * PI) / 4 + turn;
    for (var k = 0; k < 3; k++) {
      var end = 201 + (DROP * j) / 4 + 76 * k + 340 * TILT * Math.sin(t);
      var start = [p[0], end - 30 * Math.sin(t)];
      var tip = [p[0] + 81 * Math.cos(t), end];
      stroke(shape([start, tip], true), "635b4f", 13);
      stroke(shape([[start[0], start[1] - 4], [tip[0], tip[1] - 4]], true), "ccb592", 7);
    }
  }
  function ring(y) {
    function corners(radius) {
      return [0, 1, 2, 3, 4, 5, 6, 7].map(function (i) {
        var t = (i * PI) / 4 + turn;
        return [450 + radius * Math.cos(t), 180 + y + radius * TILT * Math.sin(t)];
      });
    }
    function along(p, q) {
      return lay(
        new DOMMatrix().translate(p[0], p[1]).rotate((Math.atan2(q[1] - p[1], q[0] - p[0]) * 180) / PI + 90),
      );
    }
    var outer = corners(275);
    var inner = corners(244);
    for (var i = 0; i < 8; i++) {
      var side = i < 4 ? outer : inner;
      var p = side[i];
      var q = side[(i + 1) % 8];
      var face = shape([p, q, [q[0], q[1] + 14], [p[0], p[1] + 14]]);
      fill(face, i % 4 === 0 || i % 4 === 3 ? "side" : "stud");
      fill(face, along(p, q));
    }
    for (i = 0; i < 8; i++) {
      var n = (i + 1) % 8;
      var board = shape([outer[i], outer[n], inner[n], inner[i]]);
      fill(board, "pine");
      fill(board, along(outer[i], outer[n]), 0.87);
      stroke(shape([outer[i], inner[i]], true), "846f55", 1.4);
      stroke(shape([outer[i], outer[n]], true), "f5e4c7", 1);
      dot((outer[i][0] + inner[i][0]) / 2, (outer[i][1] + inner[i][1]) / 2, 1.8, "5f5950");
    }
  }

  // The drafting lines stand still behind the helix.
  var dashes = new Path2D("M450 0V666M0 376L900 323M69 83V523M831 83V523M32 210H872M106 592H816");
  var sizes = new Path2D(
    "M52 210h34m-17-17v34m745-17h34m-17-17v34M433 592h34m-17-17v34M44 210v240m-13-240h26M31 450h26m-21-232 16-16" +
      "M36 458l16-16m806-252v240m-13-240h26m-26 240h26m-21-232 16-16m-16 256 16-16",
  );
  var circle = new Path2D();
  circle.ellipse(450, 478, 412, 149, 0, 0, 2 * PI);

  function draw() {
    var scale = canvas.width / BOX.w;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(scale, 0, 0, scale, -BOX.x * scale, -BOX.y * scale);
    ctx.setLineDash([8, 9]);
    stroke({ path: dashes }, "598e91", 1, 0.5);
    ctx.setLineDash([]);
    stroke({ path: sizes }, "538989", 1.3, 0.67);
    stroke({ path: circle }, "528584", 1, 0.67);
    glow(476, 476, 421, 167, ["193a4087", "1431334f", "17313900"], 0.68);
    glow(466, 483, 332, 117, ["193a4087", "1431334f", "17313900"], 0.68);
    for (var j = 0; j < 8; j++) {
      var p = foot(j);
      glow(p[0] + 18, p[1] + 287, 63, 13, ["162e31c7", "152c2c00"]);
      glow(p[0] + 4, p[1] + 286, 24, 6, ["162e31c7", "152c2c00"]);
    }
    // Back to front: the far half turns from the bottom up, the frame, then the near ones.
    // The arms at the two sides go first, as the track lies on them however far they turn.
    arms(0);
    arms(4);
    track(5, 6, "occlusion");
    track(3, 4, "occlusion");
    track(1, 2, "occlusion");
    track(-1, 0);
    [5, 6, 7].forEach(function (far) {
      post(far, false);
    });
    ring(253);
    [0, 4, 1, 3, 2].forEach(function (near) {
      if (near % 4) arms(near);
      post(near, true);
    });
    ring(0);
    track(6, 7, "20323542");
    track(4, 5, "occlusion");
    track(2, 3, "occlusion");
    track(0, 1);
  }

  var still = matchMedia("(prefers-reduced-motion: reduce)");
  var drawn = null;
  function update() {
    scene.classList.toggle("is-live", !still.matches);
    if (still.matches) return;
    var view = scene.getBoundingClientRect();
    if (view.bottom < -100 || view.top > innerHeight + 100) return;
    var width = Math.round(Math.min(2, (view.width / 900) * devicePixelRatio) * BOX.w);
    // -1 as the helix comes in at the foot of the window, 0 in the middle, 1 as it leaves at the top.
    var past = (innerHeight - view.top - view.bottom) / (innerHeight + view.height);
    var degrees = SWING * Math.max(-1, Math.min(1, past));
    var key = width + " " + degrees.toFixed(2);
    if (key === drawn) return;
    drawn = key;
    if (canvas.width !== width) {
      canvas.width = width;
      canvas.height = Math.round((width * BOX.h) / BOX.w);
    }
    turn = (degrees * PI) / 180;
    draw();
  }
  var pending = false;
  function queue() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      update();
    });
  }
  canvas.setAttribute("aria-hidden", "true");
  scene.appendChild(canvas);
  addEventListener("scroll", queue, { passive: true });
  addEventListener("resize", queue);
  still.addEventListener("change", queue);
  update();
})();
