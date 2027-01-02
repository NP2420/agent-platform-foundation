"use strict";

// Answers and documents are only ever added as text, never as HTML: either could hold code.
const find = (id) => document.getElementById(id);

function show(id, text) {
  find(id).textContent = text;
  find(id).hidden = !text;
}

function sourceName(passage) {
  return `${passage.file} › ${passage.heading}`;
}

// The words of the quote, however the document breaks its lines.
function quotedPart(text, quote) {
  const words = quote.trim().split(/\s+/).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  // Whole words and numbers only, so "350" is never marked inside "1,350".
  const whole = `(?<![\\p{L}\\p{N}]|\\p{N}[.,])${words.join("\\s+")}(?![\\p{L}\\p{N}]|[.,]\\p{N})`;
  return text.match(new RegExp(whole, "iu"));
}

// Only pages of a PDF have a picture. Without one, the text below it is enough.
function showPicture(run, number, passage) {
  const picture = find("source-picture");
  picture.hidden = true;
  picture.onload = () => { picture.hidden = false; };
  picture.alt = `Picture of ${sourceName(passage)}`;
  picture.removeAttribute("src");
  if (/\.pdf$/i.test(passage.file)) picture.src = `/source/${run}/${number}`;
}

function openSource(run, passages, quote, button) {
  const passage = passages[quote.passage - 1];
  document.querySelectorAll("#quotes button").forEach((each) => {
    each.setAttribute("aria-pressed", each === button);
  });
  show("source-title", sourceName(passage));
  show("source-status", passage.status ? `Document status: ${passage.status}` : "");
  const found = quotedPart(passage.text, quote.text);
  const start = found ? found.index : passage.text.length;
  const end = found ? start + found[0].length : start;
  const mark = document.createElement("mark");
  mark.textContent = passage.text.slice(start, end);
  show("source-note", found ? "" : "The quote is on this page, but its exact place can't be shown.");
  find("source-text").replaceChildren(passage.text.slice(0, start), mark, passage.text.slice(end));
  find("source").hidden = false;
  showPicture(run, quote.passage, passage);
}

const PROBLEMS = {
  not_found: "these words aren't in the documents it was given",
  unknown_passage: "it doesn't say clearly where these words come from",
  empty: "the quote is empty",
};

function quoteItem(run, { quote, problem }, passages) {
  const item = document.createElement("li");
  const words = document.createElement("q");
  words.textContent = quote.text;
  const where = document.createElement("span");
  if (problem) {
    item.className = "unchecked";
    where.textContent = `Not verified: ${PROBLEMS[problem]}`;
    item.append(words, where);
    return item;
  }
  const passage = passages[quote.passage - 1];
  where.textContent = sourceName(passage);
  const button = document.createElement("button");
  button.type = "button";
  button.append(words, where);
  // Said here too, or a quote from a replaced document would look current until it's opened.
  if (passage.status) {
    const status = document.createElement("span");
    status.className = "status";
    status.textContent = `Document status: ${passage.status}`;
    button.append(status);
  }
  button.addEventListener("click", () => openSource(run, passages, quote, button));
  item.append(button);
  return item;
}

const WARNINGS = {
  answered: "",
  unverified: "Unverified: this answer isn't fully backed by quotes from the documents.",
  declined: "No answer found in the documents.",
};

function showReply(question, { run_id, answer, not_saved }) {
  show("asked", question);
  show("warning", WARNINGS[answer.status]);
  const declined = answer.status === "declined";
  show("answer", declined && answer.text ? `This isn't checked: ${answer.text}` : answer.text);
  // Quotes beside "no answer" would look like proof of something.
  const quotes = declined ? [] : answer.quotes;
  find("quotes").replaceChildren(...quotes.map((each) => quoteItem(run_id, each, answer.passages)));
  find("quotes-title").hidden = quotes.length === 0;
  show("run", not_saved ? `This run wasn't fully saved: ${not_saved}.` : `Saved as run ${run_id}`);
  find("reply").dataset.status = answer.status;
  // Nothing can be marked if nothing was saved.
  find("mark").hidden = Boolean(not_saved);
  find("mark").reset();
  find("mark").dataset.run = run_id;
  find("marked").textContent = "";
  find("reply").hidden = false;
  find("quotes").querySelector("button")?.click();
}

// The browser's own words for a server that's gone say nothing useful.
const reason = (error) =>
  error instanceof TypeError ? "The server has stopped. Start it again." : error.message;

async function send(address, body) {
  const response = await fetch(address, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const reply = await response.json();
  if (!response.ok) throw new Error(reply.error);
  return reply;
}

find("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  // The Enter key gets here even while the button is disabled.
  if (find("send").disabled) return;
  const question = find("question").value;
  const started = Date.now();
  const elapsed = () => `${Math.round((Date.now() - started) / 1000)} s`;
  const tick = () => { find("seconds").textContent = elapsed(); };
  const timer = setInterval(tick, 1000);
  tick();
  find("state").textContent = "Searching, answering, and checking the quotes…";
  find("send").disabled = true;
  find("reply").hidden = true;
  find("source").hidden = true;
  let result;
  try {
    showReply(question, await send("/ask", { question }));
    result = `Done in ${elapsed()}.`;
  } catch (error) {
    result = reason(error);
  }
  clearInterval(timer);
  find("seconds").textContent = "";
  find("state").textContent = result;
  find("send").disabled = false;
});

find("mark").addEventListener("submit", async (event) => {
  event.preventDefault();
  const run = find("mark").dataset.run;
  const good = event.submitter?.value === "good";
  const buttons = find("mark").querySelectorAll("button");
  // A second click could reach the server first, and the wrong mark would stay.
  for (const button of buttons) button.disabled = true;
  let result = `Marked as ${good ? "good" : "bad"}. Only this computer has it.`;
  try {
    await send(`/mark/${run}`, { good, note: find("note").value });
  } catch (error) {
    result = `Not saved: ${reason(error)}`;
  }
  for (const button of buttons) button.disabled = false;
  // Another question may have been asked meanwhile.
  if (run === find("mark").dataset.run) find("marked").textContent = result;
});

find("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    find("form").requestSubmit();
  }
});
