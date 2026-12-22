"use strict";
// Shared by the agent console and the customer help page.
// SECURITY: ticket and document text is untrusted customer content. It is only ever
// inserted as text nodes (via el()), never parsed as HTML, so it cannot inject scripts.

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, options = {}) {
  const init = { ...options, headers: { ...(options.headers || {}) } };
  if (init.json !== undefined) {
    init.body = JSON.stringify(init.json);
    init.headers["Content-Type"] = "application/json";
    delete init.json;
  }
  if (api.token) init.headers.Authorization = `Bearer ${api.token}`;
  let response;
  try { response = await fetch(path, init); }
  catch { throw new ApiError(0, "Can't reach the server. Check your connection and try again."); }
  if (response.status === 204) return null;
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && api.token && api.onSignedOut) api.onSignedOut();
  if (!response.ok) throw new ApiError(response.status, friendlyError(response, body));
  return body;
}

// Set by the agent console after sign-in; the customer page never has a token.
api.token = null;
api.onSignedOut = null;

function friendlyError(response, body) {
  if (Array.isArray(body.detail)) {
    return "Please check: " + body.detail.map((d) => `${humanize(String(d.loc.at(-1)))} (${d.msg.toLowerCase()})`).join("; ");
  }
  const known = {
    403: "Your account isn't allowed to do that. Ask an admin.",
    429: "Too many requests. Please wait a minute and try again.",
    502: "The AI gave an unusable answer. Please try again.",
    503: body.detail || "A service is temporarily unavailable. Please try again shortly.",
    500: `Something went wrong on our side. Reference: ${body.request_id || response.headers.get("X-Request-ID") || "n/a"}`,
  };
  return known[response.status] || body.detail || response.statusText;
}

function toast(message, isError = false) {
  const box = document.getElementById("toast");
  box.textContent = message;
  box.className = isError ? "toast error" : "toast";
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (box.hidden = true), isError ? 8000 : 3500);
}

async function busy(button, task, label) {
  const original = button.textContent;
  button.disabled = true;
  if (label) button.textContent = label;
  try { return await task(); }
  catch (err) { toast(err.message, true); }
  finally { button.disabled = false; button.textContent = original; }
}

// ---------- human-friendly wording ------------------------------------------------
const humanize = (code) => code ? code.charAt(0).toUpperCase() + code.slice(1).replaceAll("_", " ") : "—";

const LABELS = {
  status: {
    new: "New", triaged: "Triaged", awaiting_approval: "Needs approval",
    escalated: "Escalated", resolved: "Resolved", closed: "Closed",
  },
  category: {
    billing: "Billing", technical: "Technical", account_access: "Account access",
    refund: "Refund", subscription: "Subscription", general: "General",
  },
  team: { billing: "Billing team", technical: "Technical team", accounts: "Accounts team", general: "General support" },
  outcome: {
    auto_resolve: "Answered by AI", needs_approval: "Sent to an agent for approval", escalate: "Escalated to a specialist",
  },
  reason: {
    critical_priority: "Critical issue: a human must look first",
    prompt_injection_suspected: "Message tries to manipulate the AI",
    all_auto_resolve_rules_passed: "All safety checks passed",
    no_draft: "No reply was drafted",
    draft_not_grounded_in_knowledge_base: "Reply isn't backed by a help article",
    draft_contains_unsafe_promise: "Reply makes a promise only a human may make",
    auto_resolve_disabled: "Automatic answers are switched off",
    classification_requires_human: "AI says a human should handle this",
    classification_not_automatable: "AI says this can't be automated",
    negative_sentiment: "Customer seems upset",
    draft_not_fully_answered: "Reply doesn't fully answer the question",
    injection_pattern_detected: "Known manipulation phrase found",
    injection_requires_human: "Manipulation attempt: human required",
    refund_requires_human: "Refunds always need a human",
    critical_requires_human: "Critical tickets always need a human",
    low_confidence_requires_human: "AI wasn't confident enough",
    human_required_disables_automation: "Human required, automation off",
    ai_unavailable: "AI was unavailable, handed to a human",
  },
  sentiment: { positive: "Positive", neutral: "Neutral", negative: "Negative", angry: "Angry" },
  priority: { low: "Low", medium: "Medium", high: "High", critical: "Critical" },
};

function label(kind, code) {
  if (code === null || code === undefined) return "—";
  if (kind === "reason") {
    const cat = code.match(/^category_(.+)_requires_approval$/);
    if (cat) return `${label("category", cat[1])} tickets always need approval`;
    const pr = code.match(/^priority_(.+)$/);
    if (pr) return `${label("priority", pr[1])} priority: too important for an automatic reply`;
  }
  return LABELS[kind]?.[code] ?? humanize(code);
}

function timeAgo(iso) {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  const units = [["year", 31536000], ["month", 2592000], ["day", 86400], ["hour", 3600], ["minute", 60]];
  for (const [unit, size] of units) {
    if (seconds >= size) {
      const n = Math.floor(seconds / size);
      return `${n} ${unit}${n > 1 ? "s" : ""} ago`;
    }
  }
  return "just now";
}

const fullDate = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
