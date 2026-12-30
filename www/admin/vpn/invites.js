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

  // Every invite, with its job's label; an error says why there are none
  async function read() {
    try {
      const pair = await keyStore("readonly", (s) => s.get("ed25519"));
      if (!pair) return { ok: false, error: "this browser has no signing key" };
      const [body, jobs] = await Promise.all([signed(pair.privateKey, "GET", api),
        fetch("/remote/jobs.json", { cache: "no-store" }).then((r) => r.json()).catch(() => [])]);
      if (!body.ok) return { ok: false, error: body.error };
      const labels = Object.fromEntries(jobs.map((j) => [j.id, j.label]));
      return { ok: true, invites: body.invites.map((inv) => ({ ...inv, label: labels[inv.job] || inv.job })) };
    } catch (e) {
      return { ok: false, error: e.message };
    }
  }

  return { api, b64, b64url, keyStore, signed, read };
})();
