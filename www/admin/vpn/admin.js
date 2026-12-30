"use strict";
(function () {
  const { api, b64, keyStore } = window.HARTInvites;
  const signed = (method, path, body) => window.HARTInvites.signed(signingKey, method, path, body);
  const $ = (id) => document.getElementById(id);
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
    const body = await window.HARTInvites.create(signingKey, Object.fromEntries(f), (id) => jobLabels[id] || id);
    if (!body.ok) {
      $("form-problem").textContent = "Not made: " + body.error;
      $("form-problem").hidden = false;
      return;
    }
    $("form-problem").hidden = true;
    $("link").textContent = body.link;
    $("made-to").textContent = body.invite.name + " <" + body.invite.email + ">";
    $("mail").href = body.mail;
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
