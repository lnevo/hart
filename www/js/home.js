// Motion on the home page: the freight crosses the bridge as the page scrolls, and the signal changes when it comes
// into view. Every scene is whole without this script. The steam is CSS alone.
(function () {
  var layer = document.querySelector(".layer-bridge");
  var land = layer && layer.querySelector("svg.br-land");
  if (!land) return;
  var brakes = document.querySelectorAll(".brake");
  var scenes = document.querySelector(".scenes");
  var el = function (id) {
    return document.getElementById("br-" + id);
  };

  // Rail (0,132) to (842,139) and the Warren top chord (398,64) to (736,32) meet at the vanishing point.
  var grade = 7 / 842;
  var vanishingX = 398 - (132 + grade * 398 - 64) / (grade + 32 / 338);
  var depthUnit = (625 - vanishingX) / 0.55;
  var cars = Array.from(el("train").children);
  function positionTrain(progress) {
    // The nose is at the long truss by the time the rails show, and ends at its far end, slower than the page scrolls.
    var head = 330 + 500 * progress;
    var front = head;
    var offset = 0;
    for (var i = cars.length - 1; i >= 0; i--) {
      var engine = i === cars.length - 1;
      var length = engine ? 307 : 226;
      offset += length;
      var rear = vanishingX + (head - vanishingX) * Math.exp(-offset / depthUnit);
      var at = engine ? front : rear;
      var scale = (front - rear) / length;
      cars[i].setAttribute(
        "transform",
        "matrix(" + [scale, grade * scale, 0, scale, at, 132 + grade * at].join(" ") + ")",
      );
      front = rear;
    }
  }

  var still = matchMedia("(prefers-reduced-motion: reduce)");
  // Fit the bridge to the window. Only a change of size needs it.
  function fit() {
    var box = layer.getBoundingClientRect();
    var scene = land.getBoundingClientRect();
    var sx = 1600 / scene.width;
    var sy = 520 / scene.height;
    el("crossing").setAttribute(
      "transform",
      "translate(" + (box.left - scene.left) * sx + " 345) scale(" + (box.width * sx) / 1000 + " " +
        Math.min(2, (box.width * sy) / 850) + ")",
    );
  }
  function paint() {
    var scene = land.getBoundingClientRect();
    if (scene.bottom < 0 || scene.top > innerHeight) return;
    // 0 as the top of the scene comes into view at the foot of the window, so the train is rolling before it is seen;
    // 1 as the rails pass the top. It rolls on while the bridge brakes the scroll.
    var top = layer.getBoundingClientRect().top;
    var rails = scene.top + scene.height * 0.68;
    var brake = parseFloat(getComputedStyle(brakes[0], "::after").height) || 0;
    var held = Math.min(brake, scenes.getBoundingClientRect().top - brakes[0].getBoundingClientRect().top);
    var progress = still.matches ? 0.59 : Math.min(1, Math.max(0, (innerHeight - top + held) / (innerHeight + brake + rails - top)));
    positionTrain(progress);
  }
  var pending = false;
  function update() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      paint();
    });
  }
  addEventListener("scroll", update, { passive: true });
  addEventListener("resize", function () {
    fit();
    update();
  });
  still.addEventListener("change", update);
  fit();
  paint();

  if (!("IntersectionObserver" in window)) return;

  // Steam stops while its section is off the screen.
  new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      entry.target.classList.toggle("is-away", !entry.isIntersecting);
    });
  }).observe(document.querySelector(".layer-island"));

})();

// The signal follows the scroll. The last scene comes in at Clear and holds still while the page scrolls on: the
// signal drops to Stop, the switch is thrown, and at the foot of the page the signal clears for the diverging track.
// Scrolling back up runs the same steps in reverse. Both ways the steps come early in the hold, so the scene stays still
// on the green for the rest of it. Each step is shown for a moment, however fast the scroll. With reduced motion it stays as drawn and the page does not hold.
(function () {
  var main = document.querySelector("main");
  var scene = document.querySelector(".layer-signal");
  var above = document.querySelector(".layer-helix");
  var layers = document.querySelectorAll(".layer");
  var stops = [];
  var lamps = document.querySelector(".lamps");
  if (!lamps) return;
  var still = matchMedia("(prefers-reduced-motion: reduce)");
  // The two scenes stop where the foot of the last one meets the foot of the window.
  function fit() {
    var top = innerHeight - scene.offsetHeight;
    scene.style.setProperty("--hold-top", top + "px");
    above.style.setProperty("--hold-top", top - above.offsetHeight + "px");
    // The innermost box stops for the first scene, and each box out for the next one down.
    var boxes = [".scenes", ".brake .brake .brake", ".brake .brake"];
    var bar = parseFloat(getComputedStyle(scene).scrollMarginTop);
    var brake = parseFloat(getComputedStyle(document.querySelector(".brake"), "::after").height) || 0;
    var at = document.querySelector(".hero-bleed").offsetHeight;
    stops = [];
    boxes.forEach(function (box, i) {
      stops.push(at + i * brake);
      document.querySelector(box).style.setProperty("--stop", bar - at - i * brake + "px");
      at += layers[i].offsetHeight;
    });
  }
  // The browser does not count the brakes when it brings a button or a #link into view, so the page goes to the scene's stop.
  function bring(layer) {
    var i = Array.from(layers).indexOf(layer);
    if (i < 0 || still.matches) return;
    var hold = parseFloat(getComputedStyle(document.querySelector(".scenes"), "::after").height);
    scrollTo({ top: i < stops.length ? stops[i] + 1 : document.documentElement.scrollHeight - innerHeight - hold, behavior: "instant" });
  }
  // Aspect, and whether the points lie for the diverging track.
  var steps = [["clear", 0], ["stop", 0], ["stop", 1], ["diverging", 1]];
  var shown = -1;
  var target = 0;
  var timer = 0;
  // How much of the hold is left below, 0 at the foot of the page and 1 where the scene lets go, as each step is due.
  var goingDown = [0.83, 0.68, 0.53];
  var goingUp = [0.32, 0.17, 0.035];
  var down = true;
  var turn = 0;
  function show(step) {
    shown = step;
    lamps.dataset.aspect = steps[step][0];
    lamps.style.setProperty("--thrown", steps[step][1]);
  }
  function walk() {
    timer = 0;
    if (shown === target) return;
    show(shown + (target > shown ? 1 : -1));
    timer = setTimeout(walk, 300);
  }
  function paint() {
    main.classList.toggle("holds-signal", !still.matches);
    if (still.matches) {
      clearTimeout(timer);
      timer = 0;
      shown = -1;
      delete lamps.dataset.aspect;
      lamps.style.removeProperty("--thrown");
      return;
    }
    var hold = parseFloat(getComputedStyle(document.querySelector(".scenes"), "::after").height);
    var left = document.documentElement.scrollHeight - innerHeight - scrollY;
    // The direction changes only after 12 pixels the other way, so a shaky finger does not throw the switch.
    if (shown < 0 || (down ? left < turn : left > turn)) turn = left;
    else if (Math.abs(left - turn) > 12) {
      down = !down;
      turn = left;
    }
    target = (down ? goingDown : goingUp).filter(function (due) {
      return left / hold < due;
    }).length;
    if (shown < 0) show(target);
    else if (!timer) walk();
  }
  var pending = false;
  function update() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      paint();
    });
  }
  addEventListener("scroll", update, { passive: true });
  addEventListener("resize", function () {
    fit();
    update();
  });
  // Late fonts change a scene's height without a change of window.
  if (window.ResizeObserver) {
    var sizes = new ResizeObserver(fit);
    sizes.observe(document.querySelector(".hero-bleed"));
    layers.forEach(function (layer) {
      sizes.observe(layer);
    });
  }
  still.addEventListener("change", function () {
    paint();
    fit();
  });
  document.addEventListener("focusin", function (event) {
    if (event.target.matches(":focus-visible")) bring(event.target.closest(".layer"));
  });
  function follow() {
    if (location.hash) bring(document.getElementById(location.hash.slice(1)));
  }
  addEventListener("hashchange", follow);
  addEventListener("load", follow);
  // The brakes have their room only once paint() has marked the page.
  paint();
  fit();
})();
