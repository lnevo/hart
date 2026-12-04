"use strict";
(function () {
  const api = "/api/admin/invites";
  const $ = (id) => document.getElementById(id);
  const b64 = (buf) => btoa(String.fromCharCode.apply(null, new Uint8Array(buf)));
  const b64url = (bytes) => b64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const iso = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
  let signingKey = null;
  let jobLabels = {};

  async function loadJobs() {
    const res = await fetch("/remote/jobs.json", { cache: "no-store" });
    if (!res.ok) throw new Error("the job list answered " + res.status);
    const jobs = await res.json();
    const select = $("job");
    select.textContent = "";
    jobs.forEach((j) => {
      jobLabels[j.id] = j.label;
      select.appendChild(new Option(j.label, j.id));
    });
  }

  function canonical(obj) {
    const sorted = {};
    Object.keys(obj).sort().forEach((k) => { sorted[k] = obj[k]; });
    return new TextEncoder().encode(JSON.stringify(sorted));
  }

  async function signed(method, path, body) {
    if (!signingKey) return { ok: false, error: "this browser has no signing key" };
    const text = body === undefined ? "" : JSON.stringify(body);
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))))
      .map((b) => b.toString(16).padStart(2, "0")).join("");
    const time = String(Math.floor(Date.now() / 1000));
    const nonce = b64url(crypto.getRandomValues(new Uint8Array(16)));
    const sig = await crypto.subtle.sign({ name: "Ed25519" }, signingKey,
      new TextEncoder().encode(method + "\n" + path + "\n" + time + "\n" + nonce + "\n" + hash));
    const headers = { "X-Admin-Time": time, "X-Admin-Nonce": nonce, "X-Admin-Sig": b64(sig) };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    try {
      const res = await fetch("/remote" + path, { method, headers, body: body === undefined ? undefined : text, cache: "no-store" });
      return await res.json();
    } catch (e) {
      return { ok: false, error: "the portal did not answer" };
    }
  }

  function keyStore(mode, fn) {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open("hart-remote-admin", 1);
      open.onupgradeneeded = () => open.result.createObjectStore("keys");
      open.onerror = () => reject(open.error);
      open.onsuccess = () => {
        const tx = open.result.transaction("keys", mode);
        const req = fn(tx.objectStore("keys"));
        tx.oncomplete = () => resolve(req && req.result);
        tx.onerror = () => reject(tx.error);
      };
    });
  }

  async function showKey(pair) {
    signingKey = pair.privateKey;
    $("pub").textContent = b64(await crypto.subtle.exportKey("raw", pair.publicKey));
    $("key-state").textContent = "This browser holds the signing key. It cannot be copied out; a lost key means making a new one and giving the home network the new public key.";
    $("key-public").hidden = false;
    $("make-key").hidden = true;
    $("new").hidden = false;
    list();
  }

  async function loadKey() {
    if (!crypto.subtle) {
      $("key-state").textContent = "This page needs HTTPS and a current browser.";
      return;
    }
    const pair = await keyStore("readonly", (s) => s.get("ed25519"));
    if (pair) return showKey(pair);
    $("key-state").textContent = "This browser has no signing key. Invites can only be made from a browser that holds it.";
    $("make-key").hidden = false;
  }

  async function makeKey() {
    let pair;
    try {
      pair = await crypto.subtle.generateKey({ name: "Ed25519" }, false, ["sign", "verify"]);
    } catch (e) {
      $("key-state").textContent = "This browser cannot make Ed25519 keys (" + e.message + "). Use a current Chrome, Safari or Firefox.";
      return;
    }
    await keyStore("readwrite", (s) => s.put(pair, "ed25519"));
    showKey(pair);
  }

  async function makeInvite(ev) {
    ev.preventDefault();
    const f = new FormData($("form"));
    const created = Date.now();
    const invite = {
      v: 1,
      invite_id: "inv_" + b64url(crypto.getRandomValues(new Uint8Array(18))),
      name: String(f.get("name")).trim(),
      email: String(f.get("email")).trim(),
      job: String(f.get("job")),
      session_date: String(f.get("session_date")),
      invite_expires: iso(created + Number(f.get("hours")) * 3600 * 1000),
      created: iso(created),
    };
    const sig = await crypto.subtle.sign({ name: "Ed25519" }, signingKey, canonical(invite));
    const body = await signed("POST", api, { invite, invite_sig: b64(sig) });
    if (!body.ok) {
      $("form-problem").textContent = "Not made: " + body.error;
      $("form-problem").hidden = false;
      return;
    }
    $("form-problem").hidden = true;
    const link = location.origin + "/remote/#" + invite.invite_id;
    $("link").textContent = link;
    $("made-to").textContent = invite.name + " <" + invite.email + ">";
    $("mail").href = "mailto:" + encodeURIComponent(invite.email) + "?subject=" + encodeURIComponent("Your invite: " + (jobLabels[invite.job] || invite.job) + ", " + invite.session_date)
      + "&body=" + encodeURIComponent("Open this link on the device you will use, within " + f.get("hours") + " hours:\n\n" + link + "\n");
    $("made").hidden = false;
    const job = $("job").value;
    $("form").reset();
    $("job").value = job;
    list();
  }

  function cell(text) {
    const td = document.createElement("td");
    td.textContent = text || "";
    return td;
  }

  async function list() {
    const body = await signed("GET", api);
    const tbody = $("list");
    tbody.textContent = "";
    if (!body.ok) {
      tbody.innerHTML = "";
      const tr = document.createElement("tr");
      const td = cell("Could not read the invites: " + body.error);
      td.colSpan = 6;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    if (!body.invites.length) {
      tbody.innerHTML = "<tr><td colspan='6'>None yet.</td></tr>";
      return;
    }
    body.invites.forEach((inv) => {
      const tr = document.createElement("tr");
      const key = inv.request === "active" ? "active " + (inv.address || "")
        : inv.request === "rejected" ? "rejected: " + (inv.reason || "") : inv.request || "";
      [inv.name, jobLabels[inv.job] || inv.job, inv.session_date, inv.state, key].forEach((t) => tr.appendChild(cell(t)));
      const td = document.createElement("td");
      if (inv.state === "open") {
        const b = document.createElement("button");
        b.className = "remote-button";
        b.type = "button";
        b.textContent = "Cancel";
        b.onclick = async () => {
          await signed("POST", api + "/" + encodeURIComponent(inv.invite_id) + "/cancel", {});
          list();
        };
        td.appendChild(b);
      }
      tr.appendChild(td);
      tbody.appendChild(tr);
    });
  }

  $("make-key").onclick = makeKey;
  $("form").onsubmit = makeInvite;
  $("copy-pub").onclick = () => navigator.clipboard.writeText($("pub").textContent);
  $("copy-link").onclick = () => navigator.clipboard.writeText($("link").textContent);
  loadJobs().catch((e) => {
    $("form-problem").textContent = "Could not load the job list (" + e.message + "); reload the page to make invites.";
    $("form-problem").hidden = false;
  }).then(loadKey);
})();
