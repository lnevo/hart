// Motion on the home page: the freight crosses the bridge as the page scrolls, and the signal changes when it comes
// into view. Every scene is whole without this script. The steam is CSS alone.
(function () {
  var layer = document.querySelector(".layer-bridge");
  var land = layer && layer.querySelector("svg.br-land");
  if (!land) return;
  var el = function (id) {
    return document.getElementById("br-" + id);
  };

  // Rail (0,132) to (842,139) and the Warren top chord (398,64) to (736,32) meet at the vanishing point.
  var grade = 7 / 842;
  var vanishingX = 398 - (132 + grade * 398 - 64) / (grade + 32 / 338);
  var depthUnit = (625 - vanishingX) / 0.55;
  var cars = Array.from(el("train").children);
  function positionTrain(progress) {
    // From the left end of the bridge to clear of its right end.
    var head = 250 + 669 * progress;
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
    // 0 as the rails come into view at the foot of the window, 1 as they pass the top.
    var rails = scene.top + scene.height * 0.68;
    var progress = still.matches ? 0.56 : Math.min(1, Math.max(0, (innerHeight - rails) / innerHeight));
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

// The signal follows the scroll. It drops from Clear to Stop as the last scene comes in. The page then holds still:
// scrolling on throws the switch, and a little more clears the signal for the diverging track. Scrolling back up takes
// it all back. With reduced motion it stays as drawn and the page does not hold.
(function () {
  var main = document.querySelector("main");
  var scene = document.querySelector(".layer-signal");
  var above = document.querySelector(".layer-helix");
  var lamps = document.querySelector(".lamps");
  if (!lamps) return;
  var still = matchMedia("(prefers-reduced-motion: reduce)");
  // The two scenes stop where the foot of the last one meets the foot of the window.
  function fit() {
    var top = innerHeight - scene.offsetHeight;
    scene.style.setProperty("--hold-top", top + "px");
    above.style.setProperty("--hold-top", top - above.offsetHeight + "px");
  }
  function paint() {
    main.classList.toggle("holds-signal", !still.matches);
    if (still.matches) {
      delete lamps.dataset.aspect;
      lamps.style.removeProperty("--thrown");
      return;
    }
    // 0 as the scene stops, 1 at the foot of the page.
    var hold = parseFloat(getComputedStyle(main, "::after").height);
    var left = document.documentElement.scrollHeight - innerHeight - scrollY;
    var held = 1 - left / hold;
    var arriving = left - hold > innerHeight * 0.12;
    lamps.dataset.aspect = arriving ? "clear" : held < 0.8 ? "stop" : "diverging";
    lamps.style.setProperty("--thrown", Math.min(1, Math.max(0, (held - 0.2) / 0.35)).toFixed(3));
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
    sizes.observe(scene);
    sizes.observe(above);
  }
  still.addEventListener("change", update);
  fit();
  paint();
})();
