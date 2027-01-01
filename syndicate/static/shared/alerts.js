/* Blowout-under alerts the app sends by itself: a banner at the top of the page, plus a browser notification when you allowed it.
   Display only: it never places a bet. Off (and silent) until scenario/blowout_alerts.json says on. The server answers with one small file, so this costs almost nothing. */
(function () {
  "use strict";
  var DISMISS = "syn_alert_dismissed", NOTIFIED = "syn_alert_notified", timer = null, bar = null;
  function get(k) { try { return JSON.parse(localStorage.getItem(k) || "[]"); } catch (e) { return []; } }
  function put(k, v) { try { localStorage.setItem(k, JSON.stringify(v.slice(-60))); } catch (e) { /* private mode */ } }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function price(p) { return p == null ? "-" : (p > 0 ? "+" + p : String(p)); }
  function line(a) {
    if (a.detail) return a.detail;
    var t = [];
    if (a.fanatics) t.push("Fanatics " + a.fanatics.line + ", under " + price(a.fanatics.under));
    if (a.alt) t.push(a.alt.book + " " + a.alt.line + ", under " + price(a.alt.under) + (a.alt.outlier ? " (may move soon)" : ""));
    return t.join("  |  ");
  }
  function ensureBar() {
    if (bar) return bar;
    bar = el("div", "syn-alerts"); bar.setAttribute("role", "status"); bar.style.cssText = "position:sticky;top:0;z-index:9999;font:14px/1.35 system-ui,sans-serif";
    document.body.insertBefore(bar, document.body.firstChild); return bar;
  }
  function notify(a) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    var seen = get(NOTIFIED); if (seen.indexOf(a.key || a.id) >= 0) return; seen.push(a.key || a.id); put(NOTIFIED, seen);
    var title = a.title, opts = { body: line(a) + (a.detail ? ". Not a bet call." : a.rule === "blowout_under_w" ? ". Fanatics has no women's lines. Not a bet call." : ". Fanatics first. Not a bet call."), tag: (a.key || a.id), data: { link: a.link } };
    function direct() {      // desktop browsers; Chrome on Android refuses this constructor, so it ends here quietly
      try { var n = new Notification(title, opts); n.onclick = function () { window.focus(); location.href = a.link; }; } catch (e) { /* no notification possible here: the banner still shows */ }
    }
    // Chrome on Android only shows a notification through a service worker registration; use that first and fall back to the constructor.
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/static/shared/sw.js").then(function (reg) { return reg.showNotification(title, opts); }).catch(direct);
    } else direct();
  }
  function pushNote(r, b) {      // phone push is not set up: say so, so it cannot stay hidden (shown again after 6 hours if dismissed)
    var ps = r.push_state, old = b.querySelector(".syn-pushnote"); if (old) old.remove();
    if (!ps || ps.on) return;
    var last = 0; try { last = Number(localStorage.getItem("syn_pushnote_hide") || 0); } catch (e) { /* private mode */ }
    if (Date.now() - last < 6 * 3600 * 1000) return;
    var n = el("div", "syn-pushnote", ps.text + " "); n.style.cssText = "background:#2a2a14;color:#ffe9a8;padding:4px 12px;font-size:13px";
    var x = el("button", null, "Hide for now"); x.type = "button"; x.style.cssText = "background:none;border:1px solid #8a7a3a;color:#ffe9a8;border-radius:8px;padding:2px 8px;font-size:12px";
    x.onclick = function () { try { localStorage.setItem("syn_pushnote_hide", String(Date.now())); } catch (e) { /* private mode */ } n.remove(); }; n.appendChild(x); b.appendChild(n);
  }
  function paint(r) {
    paint0(r); if (r.push_state && !r.push_state.on) pushNote(r, ensureBar()); else if (bar) { var o = bar.querySelector(".syn-pushnote"); if (o) o.remove(); }
  }
  function paint0(r) {
    var open = (r.alerts || []).filter(function (a) { return a.status === "open" && get(DISMISS).indexOf(a.key || a.id) < 0; });
    if (!open.length) { if (bar) bar.textContent = ""; pushOffer(r, ensureBar()); return; }
    var b = ensureBar(); b.textContent = "";
    open.forEach(function (a) {
      var row = el("div", "syn-alert"); row.style.cssText = "background:#10343a;color:#e8fff8;border-bottom:2px solid #4fe0c0;padding:8px 12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap";
      var t = el("div", null); t.style.flex = "1 1 260px";
      var h = el("strong", null, a.parts ? "" : a.title);
      if (a.parts) a.parts.forEach(function (p) { var sp = el("span", null, p.t); if (p.b) { sp.style.fontWeight = "900"; sp.style.fontSize = "1.15em"; sp.style.color = "#fff"; } h.appendChild(sp); });
      t.appendChild(h); t.appendChild(el("div", null, line(a))); row.appendChild(t);
      var open_ = el("a", null, "Open the game card"); open_.href = a.link; open_.style.cssText = "color:#8ff5dc;font-weight:700"; row.appendChild(open_);
      var x = el("button", null, "Dismiss"); x.type = "button"; x.style.cssText = "background:none;border:1px solid #4fe0c0;color:#e8fff8;border-radius:8px;padding:4px 10px";
      x.onclick = function () { var d = get(DISMISS); d.push(a.key || a.id); put(DISMISS, d); paint(r); }; row.appendChild(x);
      b.appendChild(row); notify(a);
    });
    pushOffer(r, b);
    if ("Notification" in window && Notification.permission === "default") {
      var ask = el("button", null, "Turn on browser notifications for these alerts"); ask.type = "button"; ask.style.cssText = "margin:6px 12px;border-radius:8px;padding:4px 10px";
      ask.onclick = function () { Notification.requestPermission().then(function () { paint(r); }); }; b.appendChild(ask);
    }
  }
  function b64uBytes(s) { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "="; var raw = atob(s), out = new Uint8Array(raw.length); for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i); return out; }
  var pushDone = false, pushMsg = "", pushBad = false, pushBusy = false, pushReg = null;
  function setPush(text, bad) { pushMsg = text || ""; pushBad = !!bad; var m = document.querySelector(".syn-pushmsg"); if (m) { m.textContent = pushMsg; m.style.color = pushBad ? "#ffb4a8" : "#bff5dc"; } }
  function postSub(sub) {      // the server's own answer decides: ok only when it says ok (it answers 200 with {ok:false,why} when the switch is off or the subscription is malformed)
    return fetch("/api/ask/push/subscribe", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sub.toJSON ? sub.toJSON() : sub) })
      .then(function (res) { return res.json().catch(function () { return {}; }).then(function (j) { if (!res.ok || !j || j.ok !== true) throw new Error("the server answered " + res.status + (j && j.why ? " (" + j.why + ")" : "")); return j; }); });
  }
  function workerActive(reg) {      // a freshly registered worker is not active for a moment; subscribing before that fails
    return new Promise(function (resolve, reject) {
      if (reg.active) return resolve(reg);
      var w = reg.installing || reg.waiting, done = false;
      var t = setTimeout(function () { if (!done) { done = true; reject(new Error("the browser did not start the alerts worker in 10 seconds")); } }, 10000);
      if (!w) return setTimeout(function () { reg.active ? resolve(reg) : reject(new Error("no alerts worker")); }, 1500);
      w.addEventListener("statechange", function () { if (!done && w.state === "activated") { done = true; clearTimeout(t); resolve(reg); } });
    });
  }
  function subscribeOnce(reg, key) { return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64uBytes(key) }); }
  function signUp(reg, key) {      // permission, an active worker, subscribe (one retry), the server's ok; every failure says what happened and leaves the button
    if (pushBusy) return; pushBusy = true; setPush("Asking this browser for permission...", false);
    var perm = window.Notification && Notification.requestPermission ? Notification.requestPermission() : Promise.resolve("unsupported");
    return Promise.resolve(perm).then(function (p) {
      if (p === "denied") throw new Error("BLOCKED");
      if (p !== "granted") throw new Error("DISMISSED");
      setPush("Signing this phone up...", false);
      return workerActive(reg);
    }).then(function () { return subscribeOnce(reg, key).catch(function () { return new Promise(function (r) { setTimeout(r, 1500); }).then(function () { return subscribeOnce(reg, key); }); }); })
      .then(postSub).then(function () { pushDone = true; setPush("Phone alerts are on for this phone.", false); })
      .catch(function (e) {
        var m = String((e && e.message) || e);
        if (m === "BLOCKED") setPush("Notifications are blocked for Syndicate in this browser. To allow them: tap the lock (or the three dots, then Site settings) next to the address, open Notifications, choose Allow, then reload this page and tap the button again.", true);
        else if (m === "DISMISSED") setPush("You closed the permission question without choosing. Tap the button again and choose Allow.", true);
        else setPush("Sign-up failed: " + m + ". Tap the button to try again.", true);
      }).then(function () { pushBusy = false; });
  }
  function pushOffer(r, b) {      // Web Push: alerts on the phone even when Syndicate is closed. Only when the server turned it on and gave its public key.
    if (!r.push || !r.push.on) return;
    var ios = /iPhone|iPad|iPod/.test(navigator.userAgent), standalone = window.navigator.standalone === true || (window.matchMedia && matchMedia("(display-mode: standalone)").matches);
    if (ios && !standalone) { b.appendChild(el("div", null, "To get these alerts on an iPhone with Syndicate closed: tap Share, then Add to Home Screen, and open Syndicate from the new icon.")); return; }
    var box = el("div", "syn-pushbox"); box.style.cssText = "padding:2px 12px";
    var msg = el("div", "syn-pushmsg", pushMsg); msg.style.cssText = "font-size:13px;margin:4px 0;color:" + (pushBad ? "#ffb4a8" : "#bff5dc"); box.appendChild(msg);
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) { msg.textContent = "This browser cannot receive phone alerts (use Chrome on Android, or Safari from the Home Screen icon on an iPhone)."; msg.style.color = "#ffb4a8"; b.appendChild(box); return; }
    var later = false; try { later = localStorage.getItem("syn_push_later") === "1"; } catch (x) { /* private mode */ }
    if (pushDone) { if (!pushMsg) msg.textContent = "Phone alerts are on for this phone."; b.appendChild(box); return; }
    var reg0 = pushReg ? Promise.resolve(pushReg) : navigator.serviceWorker.register("/static/shared/sw.js");
    var btn = el("button", null, "Get these alerts on this phone, even when Syndicate is closed"); btn.type = "button"; btn.style.cssText = "margin:6px 12px 6px 0;border-radius:8px;padding:6px 10px";
    var lt = el("button", null, "Not now"); lt.type = "button"; lt.style.cssText = "margin:6px 0;border-radius:8px;padding:6px 10px";
    var link = el("button", null, "Phone alerts"); link.type = "button"; link.style.cssText = "background:none;border:0;color:#8ff5dc;text-decoration:underline;margin:4px 0;padding:2px 0;font-size:13px";
    btn.onclick = function () { reg0.then(function (reg) { pushReg = reg; return signUp(reg, r.push.key); }).catch(function (e) { setPush("Sign-up failed: " + String((e && e.message) || e) + ". Tap the button to try again.", true); pushBusy = false; }); };
    lt.onclick = function () { try { localStorage.setItem("syn_push_later", "1"); } catch (x) { /* private mode */ } btn.remove(); lt.remove(); link.style.display = ""; };
    link.onclick = function () { try { localStorage.removeItem("syn_push_later"); } catch (x) { /* private mode */ } link.style.display = "none"; box.appendChild(btn); box.appendChild(lt); };
    if (later) { box.appendChild(link); } else { link.style.display = "none"; box.appendChild(btn); box.appendChild(lt); box.appendChild(link); }
    b.appendChild(box);
    reg0.then(function (reg) { pushReg = reg; return reg.pushManager.getSubscription().then(function (sub) {      // already signed up in this browser: tell the server again (idempotent), the button goes only on the server's ok
      if (sub && !pushDone && !pushBusy) return postSub(sub).then(function () { pushDone = true; setPush("Phone alerts are on for this phone.", false); btn.remove(); lt.remove(); }).catch(function () { /* the button stays; a tap fixes it */ });
    }); }).catch(function () { /* push not available here */ });
  }
  function tick() {
    if (document.hidden) return;
    fetch("/api/ask/alerts", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (r) {
      if (!r || !r.on) { if (timer) { clearInterval(timer); timer = null; } if (bar) bar.textContent = ""; return; }      // off: stop asking until the page is reloaded
      paint(r);
    }).catch(function () { /* keep the last banner */ });
  }
  tick(); timer = setInterval(tick, 20000);
})();
