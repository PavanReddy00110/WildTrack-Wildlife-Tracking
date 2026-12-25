/* UI-only enhancements: theme toggle, scroll reveal, count-up, navbar shadow. No app logic. */
(function () {
  var root = document.documentElement;
  root.classList.add("js");

  // Theme toggle
  var btn = document.getElementById("theme-toggle");
  if (btn) btn.addEventListener("click", function () {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("wt-theme", next); } catch (e) {}
  });

  // Navbar shadow + scroll progress
  var nav = document.querySelector(".navbar"), bar = document.querySelector(".scroll-progress");
  function onScroll() {
    var y = window.scrollY || 0, h = document.documentElement.scrollHeight - window.innerHeight;
    if (nav) nav.classList.toggle("scrolled", y > 8);
    if (bar) bar.style.width = (h > 0 ? (y / h) * 100 : 0) + "%";
  }
  window.addEventListener("scroll", onScroll, { passive: true }); onScroll();

  // Scroll reveal
  var targets = document.querySelectorAll(".feature-card, .section-heading, .bottom-cta, .aside-points span");
  targets.forEach(function (el, i) { el.classList.add("reveal"); el.style.setProperty("--d", (i % 4) * 0.08 + "s"); });
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { threshold: 0.15 });
    targets.forEach(function (el) { io.observe(el); });
  } else targets.forEach(function (el) { el.classList.add("in"); });

  // Count-up on dashboard stat numbers (static server-rendered values only)
  document.querySelectorAll(".stat-value").forEach(function (el) {
    var end = parseInt(el.textContent, 10);
    if (isNaN(end) || end <= 0 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var t0 = null, dur = 900;
    (function step(t) {
      if (t0 === null) t0 = t;
      var p = Math.min((t - t0) / dur, 1);
      el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step); else el.textContent = end;
    })(performance.now());
  });
})();
