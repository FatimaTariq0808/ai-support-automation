"use strict";
// Customer help page. Uses only the public /support endpoints, which never expose
// internal data (AI analysis, drafts, routing). Helpers come from common.js.

let polling = null;

function showPane(name) {
  document.querySelectorAll(".switch button").forEach((b) => b.classList.toggle("active", b.dataset.pane === name));
  document.getElementById("pane-contact").hidden = name !== "contact";
  document.getElementById("pane-status").hidden = name !== "status";
}

function renderTicket(ticket, scroll = true) {
  const box = document.getElementById("result");
  const waiting = ticket.replies.length === 0 && ["Received", "In review"].includes(ticket.status);
  box.replaceChildren(
    el("div", { class: "result-head" },
      el("div", {}, el("div", { class: "muted small" }, "Request"), el("h2", {}, ticket.subject)),
      el("span", { class: `status s-${ticket.status.toLowerCase().replaceAll(" ", "-")}` }, ticket.status)),
    el("div", { class: "ref" },
      "Your request number: ", el("code", {}, ticket.id),
      el("button", { type: "button", class: "link", onclick: () => navigator.clipboard?.writeText(ticket.id).then(() => toast("Copied")) }, "Copy")),
    el("p", { class: "muted small" }, `Sent ${timeAgo(ticket.created_at)}. Keep this number to check back later.`),
    ...(ticket.replies.length
      ? [el("h3", {}, "Our reply"), ...ticket.replies.map((r) => el("div", { class: "reply" },
          el("div", { class: "muted small" }, fullDate(r.sent_at)), el("div", { class: "reply-body" }, r.body)))]
      : [el("p", { class: "waiting" }, waiting ? "We're looking at your message…" : statusNote(ticket.status))]),
  );
  box.hidden = false;
  if (scroll) box.scrollIntoView({ behavior: "smooth", block: "start" });
  return waiting;
}

function statusNote(status) {
  return {
    "With a specialist": "A specialist from our team is handling this personally and will email you.",
    "In review": "A member of our team is reviewing your request and will reply soon.",
    Closed: "This request is closed.",
  }[status] || "We'll email you as soon as there's an update.";
}

async function fetchStatus(id, email) {
  return api(`/support/tickets/${encodeURIComponent(id)}?email=${encodeURIComponent(email)}`);
}

// After submitting, the AI works in the background. Check a few times for a reply.
function pollFor(id, email, attempts = 10) {
  clearTimeout(polling);
  polling = setTimeout(async () => {
    try {
      const ticket = await fetchStatus(id, email);
      const stillWaiting = renderTicket(ticket, false);
      if (stillWaiting && attempts > 1) pollFor(id, email, attempts - 1);
      else if (stillWaiting) document.querySelector("#result .waiting").textContent = statusNote("In review");
    } catch { /* keep the confirmation on screen */ }
  }, 3000);
}


document.querySelectorAll(".switch button").forEach((b) => b.addEventListener("click", () => showPane(b.dataset.pane)));

const description = document.querySelector("#contact-form textarea");
description.addEventListener("input", () => (document.getElementById("char-count").textContent = description.value.length));

document.getElementById("contact-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  const data = Object.fromEntries(new FormData(form));
  busy(document.getElementById("send"), async () => {
    const ticket = await api("/support/tickets", { method: "POST", json: data });
    toast("Thanks! We received your message.");
    form.elements.subject.value = ""; form.elements.description.value = "";
    document.getElementById("char-count").textContent = "0";
    renderTicket(ticket);
    pollFor(ticket.id, data.customer_email);
  }, "Sending…");
});

document.getElementById("status-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  busy(form.querySelector("button"), async () => {
    try {
      renderTicket(await fetchStatus(form.elements.ticket_id.value.trim(), form.elements.email.value.trim()));
    } catch (err) {
      if (err.status === 404) throw new Error("We couldn't find a request with that number and email.");
      throw err;
    }
  }, "Checking…");
});
