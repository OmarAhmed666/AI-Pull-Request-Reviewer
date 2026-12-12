"use strict";

// Everything shown here can contain text from a stranger's code, so elements are
// built with textContent only. Never use innerHTML in this file.

const SEVERITY_ORDER = { critical: 0, high: 1, medium: 2, low: 3 };

const form = document.getElementById("form");
const input = document.getElementById("url");
const button = document.getElementById("submit");
const statusLine = document.getElementById("status");
const notice = document.getElementById("notice");
const results = document.getElementById("results");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showStatus(text, isError = false) {
  statusLine.textContent = text;
  statusLine.className = isError ? "error" : "";
  statusLine.hidden = !text;
}

function location_(finding) {
  if (!finding.start_line) return finding.file;
  const end = finding.end_line && finding.end_line !== finding.start_line ? `-${finding.end_line}` : "";
  return `${finding.file}:${finding.start_line}${end}`;
}

function findingCard(finding) {
  const card = el("div", "finding");
  const head = el("div", "finding-head");
  head.append(el("span", `badge ${finding.severity}`, finding.severity), el("strong", "", finding.title));
  const meta = el("p", "meta", `${location_(finding)} · ${finding.category.replaceAll("_", " ")} · confidence ${finding.confidence}`);
  const fix = el("p");
  fix.append(el("b", "", "Suggestion: "), document.createTextNode(finding.suggestion));
  card.append(head, meta, el("pre", "", finding.evidence), el("p", "", finding.explanation), fix);
  return card;
}

function removedList(suppressed) {
  const details = el("details");
  details.append(el("summary", "", `${suppressed.length} comment(s) removed by the code check`));
  for (const item of suppressed) {
    details.append(el("p", "meta", `${location_(item.finding)} · ${item.finding.title} — ${item.reason}`));
  }
  return details;
}

function fillPanel(panel, result) {
  const body = panel.querySelector(".body");
  const count = panel.querySelector(".count");
  body.replaceChildren();
  if (result.status !== "ok") {
    count.textContent = "failed";
    body.append(el("p", "error", result.error.message));
    return;
  }
  const findings = [...result.report.findings].sort(
    (a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]
  );
  count.textContent = `${findings.length} finding${findings.length === 1 ? "" : "s"}`;
  if (findings.length === 0) body.append(el("p", "ok", "No issues found."));
  findings.forEach((finding) => body.append(findingCard(finding)));
  if (result.suppressed.length) body.append(removedList(result.suppressed));
}

function showNotice(data) {
  const lines = [`Reviewed ${data.reviewed_files.length} file(s) of ${data.pr.repo}#${data.pr.number}.`];
  if (data.truncated) {
    const names = data.left_out_files.join(", ");
    lines.push(`This pull request is too large: only part of it was reviewed.${names ? ` Not reviewed: ${names}` : ""}`);
  }
  if (data.skipped_files.length) lines.push(`Skipped (lock, generated or binary): ${data.skipped_files.join(", ")}`);
  notice.replaceChildren(...lines.map((line) => el("p", "", line)));
  notice.classList.toggle("warning", data.truncated);
  notice.hidden = false;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  button.disabled = true;
  notice.hidden = true;
  results.hidden = true;
  showStatus("Reviewing… this can take up to a minute.");
  try {
    const response = await fetch("api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pr_url: input.value }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      showStatus(typeof data.detail === "string" ? data.detail : "The request was not accepted.", true);
      return;
    }
    showStatus("");
    showNotice(data);
    document.querySelectorAll(".panel").forEach((panel) => fillPanel(panel, data[panel.dataset.agent]));
    results.hidden = false;
  } catch {
    showStatus("Could not reach the server.", true);
  } finally {
    button.disabled = false;
  }
});
