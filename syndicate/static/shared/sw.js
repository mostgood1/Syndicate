/* Service worker for the blowout-under alerts (Web Push). Shows the notification the push carries and opens the game card when tapped. Display only. */
self.addEventListener("push", function (e) {
  var d = {}; try { d = e.data ? e.data.json() : {}; } catch (x) { d = { title: "Syndicate alert", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Syndicate alert", { body: d.body || "", tag: "blowout-" + (d.id || ""), data: { link: d.link || "/ask" }, renotify: false }));
});
self.addEventListener("notificationclick", function (e) {
  e.notification.close(); var link = (e.notification.data && e.notification.data.link) || "/ask";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (cs) {
    for (var i = 0; i < cs.length; i++) { if ("focus" in cs[i]) { cs[i].navigate(link); return cs[i].focus(); } }
    return self.clients.openWindow(link);
  }));
});
