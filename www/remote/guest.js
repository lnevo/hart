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

  const NEEDED = ["address", "server_public_key", "endpoint", "allowed_ips", "persistent_keepalive", "layout_address", "mumble_port"];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function call(url, options) {
    let res;
    try {
      res = await fetch(url, Object.assign({ cache: "no-store" }, options));
    } catch (e) {
      return { status: 0, body: { ok: false, error: "no connection to the portal" } };
    }
    const body = await res.json().catch(() => ({ ok: false, error: "the portal did not answer" }));
    return { status: res.status, body };
  }

  function config(key, r) {
    return [
      "[Interface]",
      "PrivateKey = " + key.private,
      "Address = " + String(r.address).split("/")[0] + "/32",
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
    if (!r || NEEDED.some((f) => r[f] === undefined || r[f] === null || r[f] === "")) {
      return problem("This invite's setup is no longer here (it is cleared a week after the session) or came back incomplete.");
    }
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

  async function forgetIfUnsent() {
    const { body } = await call(api + encodeURIComponent(id));
    if (body.ok && body.state === "open") {
      localStorage.removeItem(store);
      document.getElementById("make").disabled = false;
      document.getElementById("make").onclick = make;
      show("start");
      return true;
    }
    return false;
  }

  async function poll(key) {
    for (;;) {
      const { status, body } = await call(api + encodeURIComponent(id) + "/result", { headers: { "X-Claim": key.claim } });
      if (status === 0 || status >= 500) {
        show("wait");
        await sleep(5000);
        continue;
      }
      if (status === 403) {
        if (await forgetIfUnsent()) return;
        return problem("This invite was opened on another device or browser.");
      }
      if (body.ok && body.status === "active") return ready(key, body.result);
      if (body.ok && body.status === "rejected") {
        document.getElementById("reason").textContent = (body.result && body.result.reason) || "no reason given";
        return show("rejected");
      }
      if (body.ok && body.invite_state !== "used") {
        return problem("This invite is " + body.invite_state + ".");
      }
      show("wait");
      await sleep(5000);
    }
  }

  async function make() {
    document.getElementById("make").disabled = true;
    const pair = nacl.box.keyPair();
    const key = { private: b64(pair.secretKey), public: b64(pair.publicKey), claim: b64(nacl.randomBytes(32)) };
    localStorage.setItem(store, JSON.stringify(key));
    const { status, body } = await call(api + encodeURIComponent(id) + "/key", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ public_key: key.public, claim: key.claim }),
    });
    if (status === 0 || status >= 500) {
      return poll(key);
    }
    if (!body.ok) {
      localStorage.removeItem(store);
      return problem("The portal refused the key: " + body.error + ".");
    }
    poll(key);
  }

  async function loadJob(jobId) {
    for (;;) {
      const { status, body } = await call("/remote/jobs.json");
      if (status === 200 && Array.isArray(body)) return body.find((j) => j.id === jobId) || null;
      show("wait");
      await sleep(5000);
    }
  }

  async function start() {
    if (!/^inv_[A-Za-z0-9_-]{22,60}$/.test(id)) return problem("This link is incomplete: copy the whole link from the email.");
    const { status, body } = await call(api + encodeURIComponent(id));
    if (status === 404) return problem("No invite matches this link.");
    if (!body.ok) return problem("The portal could not read the invite: " + body.error + ".");
    invite = body;
    const job = await loadJob(invite.job);
    invite.job_label = job ? job.label : invite.job;
    document.querySelectorAll("[data-job]").forEach((el) => { el.hidden = !job || el.dataset.job !== job.id; });
    fill(invite);
    document.getElementById("title").textContent = "Invite for " + invite.name;
    const saved = localStorage.getItem(store);
    if (saved) return poll(JSON.parse(saved));
    if (invite.state !== "open") return problem("This invite has been " + invite.state + ".");
    if (Date.now() > Date.parse(invite.invite_expires)) return problem("This invite link has expired.");
    if (!job) return problem("This invite is for a job this page does not know (" + invite.job + ").");
    document.getElementById("make").onclick = make;
    show("start");
  }

  start();
})();
