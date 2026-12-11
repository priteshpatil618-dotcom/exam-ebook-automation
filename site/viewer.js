(function () {
  var E = window.EBOOK, R = document.getElementById("ebook-root");
    ["contextmenu", "copy", "cut", "dragstart", "selectstart"].forEach(function (n) {
    document.addEventListener(n, function (e) { e.preventDefault(); });
  });
  document.addEventListener("keydown", function (e) {
    var k = (e.key || "").toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k.length === 1 && "cpsua".indexOf(k) > -1) e.preventDefault();
  });
  var ps = document.createElement("style");
  ps.textContent = "@media print{html{display:none!important}}";
  document.head.appendChild(ps);
  if (!document.querySelector(".wm")) {
    var svg = "<svg xmlns='http://www.w3.org/2000/svg' width='260' height='170'><text x='130' y='90' text-anchor='middle' transform='rotate(-24 130 85)' font-family='sans-serif' font-size='20' font-weight='700' fill='gray'>" + (E.wm || "") + "</text></svg>";
    var wm = document.createElement("div");
    wm.style.cssText = "position:fixed;top:0;left:0;right:0;bottom:0;pointer-events:none;z-index:40;opacity:.12;background-image:url(\"data:image/svg+xml," + encodeURIComponent(svg) + "\")";
    document.body.appendChild(wm);
  }
  var KEY = "eb_" + E.id, st = {};
  try { st = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { st = {}; }
  if (!st.a) st.a = {};
  var fs = st.fs || 0, cur = 0, shown = 10, PAGE = 10, L = ["अ", "ब", "क", "ड"];

  function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }
  function h(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function fromHash() {
    var m = /^#ch(\d+)$/.exec(location.hash);
    var n = m ? parseInt(m[1], 10) : 0;
    return n >= 1 && n <= E.chapters.length ? n : 0;
  }
  function go(n) { location.hash = n ? "#ch" + n : "#"; }
  function short(t) { var p = t.split(":"); return (p[1] || t).trim(); }
  function stat(n) {
    var a = st.a[n] || {}, items = E.chapters[n - 1].items, d = 0, r = 0;
    items.forEach(function (it, i) {
      if (a[i]) { d++; if (a[i] === it[2]) r++; }
    });
    return { d: d, r: r, n: items.length };
  }
  function scoreText(n) {
    var s = stat(n);
    return "सोडवले: " + s.d + "/" + s.n + " · बरोबर: " + s.r;
  }

  function head() {
    var t = 0;
    E.chapters.forEach(function (c) { t += c.items.length; });
    var b = h("div", "eb-head");
    b.appendChild(h("h2", null, E.title));
    b.appendChild(h("div", "eb-sub", t + " प्रश्न · " + E.chapters.length + " प्रकरणे · मोफत वाचा"));
    var tools = h("div", "eb-tools");
    var m = h("button", "eb-tb", "अ−"), p = h("button", "eb-tb", "अ+");
    m.type = "button"; p.type = "button";
    m.addEventListener("click", function () { fs = Math.max(-2, fs - 1); st.fs = fs; save(); render(false); });
    p.addEventListener("click", function () { fs = Math.min(5, fs + 1); st.fs = fs; save(); render(false); });
    tools.appendChild(m); tools.appendChild(p);
    b.appendChild(tools);
    return b;
  }

  function grid() {
    var g = h("div", "eb-grid");
    E.chapters.forEach(function (c) {
      var s = stat(c.no);
      var b = h("button", "eb-ch"); b.type = "button";
      b.appendChild(h("span", "eb-chn", "प्रकरण " + c.no));
      b.appendChild(h("span", "eb-chs", short(c.title)));
      b.appendChild(h("span", "eb-chs", s.d + "/" + s.n + " सोडवले"));
      var bar = h("div", "eb-bar"), i = h("i");
      i.style.width = Math.round(s.d * 100 / s.n) + "%";
      bar.appendChild(i); b.appendChild(bar);
      b.addEventListener("click", function () { go(c.no); });
      g.appendChild(b);
    });
    return g;
  }

  function card(n, i) {
    var it = E.chapters[n - 1].items[i];
    var ans = (st.a[n] && st.a[n][i]) || 0;
    var c = h("div", "eb-q");
    c.appendChild(h("div", "eb-qn", "प्रश्न " + (i + 1)));
    c.appendChild(h("div", "eb-qt", it[0]));
    it[1].forEach(function (o, k) {
      var b = h("button", "eb-opt"); b.type = "button";
      b.appendChild(h("span", "eb-l", L[k]));
      b.appendChild(h("span", null, o));
      if (ans) {
        if (k + 1 === it[2]) b.className += " ok";
        else if (k + 1 === ans) b.className += " bad";
      } else {
        b.addEventListener("click", function () { pick(n, i, k + 1, c); });
      }
      c.appendChild(b);
    });
    if (ans && it[3]) {
      var x = h("div", "eb-exp");
      x.appendChild(h("b", null, "स्पष्टीकरण: "));
      x.appendChild(document.createTextNode(it[3]));
      c.appendChild(x);
    }
    return c;
  }

  function pick(n, i, k, old) {
    st.a[n] = st.a[n] || {};
    st.a[n][i] = k; save();
    old.parentNode.replaceChild(card(n, i), old);
    var el = document.getElementById("eb-score");
    if (el) el.textContent = scoreText(n);
  }

  function chapter(n) {
    var c = E.chapters[n - 1], w = h("div");
    var top = h("div", "eb-head");
    top.appendChild(h("h2", null, c.title));
    var sc = h("div", "eb-score", scoreText(n)); sc.id = "eb-score";
    top.appendChild(sc);
    var rs = h("button", "eb-tb", "हे प्रकरण पुन्हा सुरू करा"); rs.type = "button";
    rs.style.marginTop = "10px";
    rs.addEventListener("click", function () {
      if (confirm("या प्रकरणाची उत्तरे पुसायची का?")) { st.a[n] = {}; save(); open(); }
    });
    top.appendChild(rs);
    w.appendChild(top);

    var list = h("div");
    for (var i = 0; i < Math.min(shown, c.items.length); i++) list.appendChild(card(n, i));
    w.appendChild(list);

    if (shown < c.items.length) {
      var more = h("button", "eb-btn", "पुढील " + PAGE + " प्रश्न ↓"); more.type = "button";
      more.addEventListener("click", function () {
        var to = Math.min(shown + PAGE, c.items.length);
        for (var j = shown; j < to; j++) list.appendChild(card(n, j));
        shown = to;
        if (shown >= c.items.length) more.style.display = "none";
      });
      w.appendChild(more);
    }

    var nav = h("div", "eb-nav");
    if (n > 1) {
      var pv = h("button", "eb-btn", "← मागील"); pv.type = "button";
      pv.addEventListener("click", function () { go(n - 1); });
      nav.appendChild(pv);
    }
    var al = h("button", "eb-btn", "सर्व प्रकरणे"); al.type = "button";
    al.addEventListener("click", function () { go(0); });
    nav.appendChild(al);
    if (n < E.chapters.length) {
      var nx = h("button", "eb-btn", "पुढील →"); nx.type = "button";
      nx.addEventListener("click", function () { go(n + 1); });
      nav.appendChild(nx);
    }
    w.appendChild(nav);
    return w;
  }

  function render(scroll) {
    R.textContent = "";
    R.style.fontSize = (16 + fs * 2) + "px";
    R.appendChild(head());
    R.appendChild(cur ? chapter(cur) : grid());
    if (scroll) window.scrollTo(0, Math.max(0, R.getBoundingClientRect().top + window.pageYOffset - 80));
  }

  function open() {
    cur = fromHash();
    shown = 10;
    if (cur) {
      var a = st.a[cur] || {}, last = -1;
      Object.keys(a).forEach(function (k) { last = Math.max(last, parseInt(k, 10)); });
      shown = Math.max(10, Math.ceil((last + 1) / 10) * 10);
    }
    render(true);
  }

  window.addEventListener("hashchange", open);
  open();
})();
