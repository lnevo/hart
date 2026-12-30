"use strict";
// The VPN invites' portal, asked with the signing key this browser keeps. Used by the VPN invites and Transportation pages.
window.HARTInvites = (() => {
  const api = "/api/admin/invites";
  const b64 = (buf) => btoa(String.fromCharCode.apply(null, new Uint8Array(buf)));
  const b64url = (bytes) => b64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  async function signed(signingKey, method, path, body) {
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

  const iso = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");

  function canonical(obj) {
    const sorted = {};
    Object.keys(obj).sort().forEach((k) => { sorted[k] = obj[k]; });
    return new TextEncoder().encode(JSON.stringify(sorted));
  }

  // Make one invite; the answer holds its link and an email ready to send
  async function create(signingKey, f, label) {
    const created = Date.now();
    const invite = {
      v: 1,
      invite_id: "inv_" + b64url(crypto.getRandomValues(new Uint8Array(18))),
      name: String(f.name).trim(),
      email: String(f.email).trim(),
      job: String(f.job),
      session_date: String(f.session_date),
      invite_expires: iso(created + Number(f.hours) * 3600 * 1000),
      created: iso(created),
    };
    const sig = await crypto.subtle.sign({ name: "Ed25519" }, signingKey, canonical(invite));
    const body = await signed(signingKey, "POST", api, { invite, invite_sig: b64(sig) });
    if (!body.ok) return body;
    const link = location.origin + "/remote/#" + invite.invite_id;
    const mail = "mailto:" + encodeURIComponent(invite.email) + "?subject=" + encodeURIComponent("Your invite: " + label(invite.job) + ", " + invite.session_date)
      + "&body=" + encodeURIComponent("Open this link on the device you will use, within " + f.hours + " hours:\n\n" + link + "\n");
    return { ok: true, invite, link, mail };
  }

  // Every invite, with its job's label; an error says why there are none
  async function read() {
    try {
      const pair = await keyStore("readonly", (s) => s.get("ed25519"));
      if (!pair) return { ok: false, error: "this browser has no signing key" };
      const [body, jobs] = await Promise.all([signed(pair.privateKey, "GET", api),
        fetch("/remote/jobs.json", { cache: "no-store" }).then((r) => r.json()).catch(() => [])]);
      if (!body.ok) return { ok: false, error: body.error };
      const labels = Object.fromEntries(jobs.map((j) => [j.id, j.label]));
      return { ok: true, key: pair.privateKey, jobs, invites: body.invites.map((inv) => ({ ...inv, label: labels[inv.job] || inv.job })) };
    } catch (e) {
      return { ok: false, error: e.message };
    }
  }

  return { api, b64, b64url, keyStore, signed, create, read };
})();
