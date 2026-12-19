(function () {
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.querySelector("#site-nav");
  var narrow = window.matchMedia("(max-width: 980px)");

  function focusable() {
    return nav ? Array.prototype.slice.call(nav.querySelectorAll("a")) : [];
  }

  function closeNav(restore) {
    if (!nav || !toggle) {
      return;
    }
    nav.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
    document.body.classList.remove("nav-open");
    if (restore) {
      toggle.focus();
    }
  }

  function openNav() {
    if (!nav || !toggle) {
      return;
    }
    nav.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
    document.body.classList.add("nav-open");
    var links = focusable();
    if (links.length) {
      links[0].focus();
    }
  }

  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      if (!narrow.matches) {
        return;
      }
      if (toggle.getAttribute("aria-expanded") === "true") {
        closeNav(false);
      } else {
        openNav();
      }
    });

    document.addEventListener("keydown", function (event) {
      if (!narrow.matches || toggle.getAttribute("aria-expanded") !== "true") {
        return;
      }
      if (event.key === "Escape") {
        closeNav(true);
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      var items = [toggle].concat(focusable());
      var first = items[0];
      var last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    });

    nav.addEventListener("click", function (event) {
      if (event.target.closest("a")) {
        closeNav(false);
      }
    });

    narrow.addEventListener("change", function () {
      if (!narrow.matches) {
        closeNav(false);
      }
    });
  }
})();
