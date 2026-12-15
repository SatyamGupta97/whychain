const sessionId = location.pathname.split("/").pop();

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => (k === "class" ? (node.className = v) : node.setAttribute(k, v)));
  children.flat().forEach((c) => node.append(c));
  return node;
}

function chainCard(c) {
  const pct = Math.round((c.depth / c.max_depth) * 100);
  const label = c.status === "mastered" ? "Explained all the way down"
    : c.status === "broke" ? `Held up for ${c.depth} of ${c.max_depth} levels`
    : `Unfinished: ${c.depth} of ${c.max_depth} levels`;

  const card = el("section", { class: `card chain ${c.status}` },
    el("h2", {}, `${c.subject}: ${c.topic}`),
    el("div", { class: "bar" }, el("span", { style: `width:${pct}%` })),
    el("p", { class: "depth" }, label),
  );

  if (c.status === "broke") {
    card.append(
      el("p", {}, el("strong", {}, "Broke at: "), c.broke_at),
      el("p", {}, el("strong", {}, "What was missing:")),
      el("ul", {}, c.missing.map((m) => el("li", {}, m))),
      el("p", { class: "explain" }, c.explanation || ""),
    );
  }

  const transcript = el("details", {}, el("summary", {}, "Transcript"));
  c.turns.forEach((t) => transcript.append(
    el("p", { class: "q" }, t.prompt),
    el("p", { class: "a" }, `${t.answer}  (${t.verdict.replace("_", " ")})`),
  ));
  card.append(transcript);
  return card;
}

fetch(`/api/sessions/${sessionId}/report`)
  .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
  .then((report) => {
    if (report.revise_first.length) {
      document.getElementById("revise").hidden = false;
      document.getElementById("revise-list").append(...report.revise_first.map((t) => el("li", {}, t)));
    }
    document.getElementById("chains").append(...report.chains.map(chainCard));
  })
  .catch(() => {
    document.getElementById("chains").append(el("p", { class: "warn" }, "Report not found."));
  });

document.getElementById("copy").onclick = () => navigator.clipboard.writeText(location.href);
