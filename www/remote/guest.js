"use strict";
(function () {
  const api = "/remote/api/guest/invite/";
  const id = decodeURIComponent(location.hash.slice(1));
  const store = "hart-remote-" + id;
  let invite = null;

  const b64 = (bytes) => btoa(String.fromCharCode.apply(null, bytes));
  const show = (name) => {
    document.querySelectorAll("main > section").forEach((s) => { s.hidden = s.id !== "s-" + name; });
  };
  const problem = (text) => { document.getElementById("problem").textContent = text; show("problem"); };
  const fill = (values) => {
    document.querySelectorAll("[data-fill]").forEach((el) => {
      if (values[el.dataset.fill] !== undefined) el.textContent = String(values[el.dataset.fill]);
    });
  };

  async function call(url, options) {
    const res = await fetch(url, Object.assign({ cache: "no-store" }, options));
    const body = await res.json().catch(() => ({ ok: false, error: "the portal did not answer" }));
    return { status: res.status, body };
  }

  function config(key, r) {
    return [
      "[Interface]",
      "PrivateKey = " + key.private,
      "Address = " + r.address + "/32",
      "",
      "[Peer]",
      "PublicKey = " + r.server_public_key,
      "Endpoint = " + r.endpoint,
      "AllowedIPs = " + r.allowed_ips,
      "PersistentKeepalive = " + r.persistent_keepalive,
      "",
    ].join("\n");
  }

  function ready(key, r) {
    const conf = config(key, r);
    const base = "http://" + r.layout_address;
    fill(Object.assign({}, invite, r, { expires: r.expires }));
    document.querySelectorAll("[data-href]").forEach((a) => {
      a.href = a.dataset.href === "sts" ? base + ":8980/sts/" : base + ":12080/";
      if (!a.textContent) a.textContent = a.href;
    });
    const qr = qrcode(0, "M");
    qr.addData(conf);
    qr.make();
    document.getElementById("qr").innerHTML = qr.createSvgTag({ cellSize: 4, margin: 4, scalable: true });
    document.getElementById("download").onclick = () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([conf], { type: "text/plain" }));
      a.download = "railroad.conf";
      a.click();
    };
    show("ready");
  }

  async function poll(key) {
    for (;;) {
      const { status, body } = await call(api + encodeURIComponent(id) + "/result", { headers: { "X-Claim": key.claim } });
      if (status === 403) return problem("This invite was opened on another device or browser.");
      if (body.ok && body.status === "active") return ready(key, body.result);
      if (body.ok && body.status === "rejected") {
        document.getElementById("reason").textContent = (body.result && body.result.reason) || "no reason given";
        return show("rejected");
      }
      if (body.ok && body.invite_state !== "used") {
        return problem("This invite is " + body.invite_state + ".");
      }
      show("wait");
      await new Promise((r) => setTimeout(r, 5000));
    }
  }

  async function make() {
    document.getElementById("make").disabled = true;
    const pair = nacl.box.keyPair();
    const key = { private: b64(pair.secretKey), public: b64(pair.publicKey), claim: b64(nacl.randomBytes(32)) };
    localStorage.setItem(store, JSON.stringify(key));
    const { body } = await call(api + encodeURIComponent(id) + "/key", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ public_key: key.public, claim: key.claim }),
    });
    if (!body.ok) {
      localStorage.removeItem(store);
      return problem("The portal refused the key: " + body.error + ".");
    }
    poll(key);
  }

  async function start() {
    if (!/^inv_[A-Za-z0-9_-]{22,60}$/.test(id)) return problem("This link is incomplete: copy the whole link from the email.");
    const { status, body } = await call(api + encodeURIComponent(id));
    if (status === 404) return problem("No invite matches this link.");
    if (!body.ok) return problem("The portal could not read the invite: " + body.error + ".");
    invite = body;
    fill(invite);
    document.getElementById("title").textContent = "Invite for " + invite.name;
    const saved = localStorage.getItem(store);
    if (saved) return poll(JSON.parse(saved));
    if (invite.state !== "open") return problem("This invite has been " + invite.state + ".");
    if (Date.now() > Date.parse(invite.invite_expires)) return problem("This invite link has expired.");
    document.getElementById("make").onclick = make;
    show("start");
  }

  start();
})();
