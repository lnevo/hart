// The owner's sorting and editing on Photos and the build timeline, on the local server only (serve_portal.py): the
// Curated / To review / Discard piles of the Historical pictures, and album, order, title and caption of the Layout
// ones. Every control saves at once to data/archive.json or data/gallery.json; js/photos.js then reads the data again.
// Load it before photos.js.
(() => {
  "use strict";
  const esc = HARTOps.esc;
  const ARCHIVE = "/api/archive/", GALLERY = "/api/gallery/";
  const NOTES = {
    curated: "On the public site.",
    review: "On topic but unconfirmed: unknown source, date or place, or a possible duplicate.",
    discard: "Duplicates and pictures that do not belong, kept here so the decision is visible."
  };

  async function canSave() {
    try {
      const pings = await Promise.all([ARCHIVE, GALLERY].map(api => fetch(api + "ping", { cache: "no-cache" })));
      return pings.every(res => res.ok);
    } catch {
      return false; // a plain file server: read only
    }
  }

  // The answer, or an error with the server's own message.
  async function post(url, body) {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const answer = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error([answer.error || "HTTP " + res.status, ...(answer.problems || [])].join("; "));
    return answer;
  }

  const option = (value, label, chosen) =>
    '<option value="' + esc(value) + '"' + (value === chosen ? " selected" : "") + '>' + esc(label) + '</option>';
  const field = (name, label, value, tall) => '<label>' + label + (tall
    ? '<textarea name="' + name + '" rows="4">' + esc(value) + '</textarea>'
    : '<input name="' + name + '" value="' + esc(value) + '">') + '</label>';
  const button = (act, label, more = "") => '<button type="button" class="tool" data-act="' + act + '"' + more + '>' + label + '</button>';

  // host: bar (the element over the filters), item(key), bucket(id), arrange(), open(key), saved().
  function mount(host) {
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.setAttribute("role", "status");
    let timer;
    function say(message, bad = false) {
      (document.querySelector("dialog[open]") || document.body).append(toast); // over the viewer when it is open
      toast.textContent = message;
      toast.classList.toggle("bad", bad);
      toast.hidden = false;
      clearTimeout(timer);
      timer = setTimeout(() => { toast.hidden = true; }, bad ? 8000 : 2600);
    }

    const editor = {
      data: null, // {archive, layout}: the two files, as last read

      bar({ collection, bucket, items = [], arranging }) {
        const historical = collection === "historical";
        host.bar.hidden = !historical && collection !== "layout";
        host.bar.innerHTML = '<p>Editing on: open a picture, or show the list, to edit it. Saved to <code>data/' +
          (historical ? "archive" : "gallery") + '.json</code> on this computer.</p>' +
          (historical ? '<div role="group" aria-label="Pile">' + editor.data.archive.buckets.map(b =>
            '<button type="button" class="tool" data-bucket="' + esc(b.id) + '" aria-pressed="' + (b.id === bucket) + '">' + esc(b.label) +
            ' ' + items.filter(item => item.bucket === b.id).length + '</button>').join("") + '</div><p>' + esc(NOTES[bucket]) + '</p>' : "") +
          (arranging === undefined ? "" : '<div>' + '<button type="button" class="tool" data-arrange aria-pressed="' + arranging + '">Arrange the photos</button></div>');
      },

      // The controls that save with one click, for the list and the viewer.
      quick(item) {
        if (item.collection === "historical") {
          return '<div class="quick" role="group" aria-label="Move to">' + editor.data.archive.buckets.map(b =>
            button("bucket", esc(b.label), ' data-to="' + esc(b.id) + '"' + (b.id === item.bucket ? ' aria-pressed="true" disabled' : ""))).join("") +
            button("to-layout", "Session night") + button("edit", "Edit") + '</div>';
        }
        if (item.collection === "layout") {
          return '<div class="quick" role="group" aria-label="Sort"><select data-act="album" aria-label="Album">' +
            editor.data.layout.albums.map(a => option(a.id, a.label, item.album)).join("") + '</select>' +
            button("up", "↑", ' aria-label="Move earlier"') + button("down", "↓", ' aria-label="Move later"') +
            button("to-archive", "To Historical review") + button("edit", "Edit") + '</div>';
        }
        return "";
      },

      // The viewer's: the same, and a form for the words.
      form(item) {
        const quick = editor.quick(item);
        if (!quick) return "";
        const why = item.bucket && item.bucket !== "curated" && item.reason
          ? '<p class="rights">' + (item.bucket === "discard" ? "Discarded" : "To review") + ': ' + esc(item.reason) + '</p>' : "";
        const words = field("title", "Title", item.title) + field("caption", "Caption", item.caption, true);
        return why + (item.origin ? '<p class="rights">Found in: ' + esc(item.origin) + '</p>' : "") + quick +
          '<form>' + words + (item.collection === "layout" ? "" :
            field("date", "Date", item.date) +
            '<label>Kind<select name="kind">' + editor.data.archive.kinds.map(k => option(k.id, k.label, item.kind)).join("") + '</select></label>' +
            field("tags", "Tags, with commas", (item.tags || []).join(", ")) +
            field("credit", "Credit", item.credit) + field("source_url", "Source address", item.source_url) +
            '<label>How sure the credit is<select name="credit_confidence">' +
              ["verified", "likely", "none"].map(c => option(c, c, item.credit_confidence || "none")).join("") + '</select></label>' +
            field("rights", "Rights", item.rights) + field("reason", "Why to review or discard", item.reason)) +
          '<button type="submit" class="tool">Save</button></form>';
      }
    };

    const gallery = (item, changes) => post(GALLERY + "item", { src: item.src, ...changes });
    const archive = (item, changes) => post(ARCHIVE + "item", { id: item.id, ...changes });
    const ACTS = {
      bucket: async (item, el) => { await archive(item, { bucket: el.dataset.to }); return "Moved to " + el.textContent; },
      "to-layout": async item => { await post(ARCHIVE + "to-layout", { id: item.id }); return "Moved to Session night, under Layout"; },
      album: async (item, el) => { await gallery(item, { album: el.value }); return "Moved to " + el.selectedOptions[0].text; },
      up: async item => { await gallery(item, { move: "up" }); return "Moved earlier"; },
      down: async item => { await gallery(item, { move: "down" }); return "Moved later"; },
      "to-archive": async item => { await gallery(item, { to_archive: true }); return "Sent to Historical, To review"; }
    };
    const keyOf = el => (el.closest("[data-entry]")?.dataset.entry) || el.closest("dialog")?.dataset.mediaId;

    let saving = false; // one save at a time, so a second click never works from the order before the first
    async function save(act) {
      if (saving) return;
      saving = true;
      try {
        const message = await act();
        await host.saved();
        say(message);
      } catch (err) {
        console.error(err);
        say("Not saved: " + err.message, true);
      } finally {
        saving = false;
      }
    }

    async function act(el) {
      const key = keyOf(el), item = host.item(key), inList = el.closest("[data-entry]");
      await save(() => ACTS[el.dataset.act](item, el));
      // The list was drawn again: back to the same button, so a picture can be moved several places.
      if (inList) document.querySelector('[data-entry="' + CSS.escape(key) + '"] [data-act="' + el.dataset.act + '"]')?.focus({ preventScroll: true });
      else document.querySelector('#item-editor [data-act="' + el.dataset.act + '"]')?.focus({ preventScroll: true });
    }

    document.addEventListener("click", event => {
      const el = event.target.closest("button");
      if (!el) return;
      if (el.dataset.bucket) host.bucket(el.dataset.bucket);
      else if ("arrange" in el.dataset) host.arrange();
      else if (el.dataset.act === "edit") {
        if (el.closest("[data-entry]")) host.open(keyOf(el));
        document.querySelector('#item-editor [name="title"]')?.focus();
      } else if (el.dataset.act) act(el);
    });
    document.addEventListener("change", event => {
      if (event.target.dataset.act === "album") act(event.target);
    });
    document.addEventListener("submit", event => {
      const form = event.target.closest("#item-editor form");
      if (!form) return;
      event.preventDefault();
      const item = host.item(keyOf(form)), changes = Object.fromEntries(new FormData(form));
      save(async () => {
        await (item.collection === "layout" ? gallery : archive)(item, changes);
        return "Saved “" + changes.title + "”";
      });
    });
    return editor;
  }

  window.HARTPhotosEdit = { canSave, mount };
})();
