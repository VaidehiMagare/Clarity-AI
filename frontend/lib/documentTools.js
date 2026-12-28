// Keep original indexes for inline citation navigation and the excerpt panel.
export function pageLinks(sources) {
  const pages = new Map();
  const names = new Map();
  sources.forEach((s, index) => {
    const doc = s.documentId || "legacy-" + index;
    const key = JSON.stringify([doc, s.page]);
    if (pages.has(key)) return;
    if (!names.has(s.name)) names.set(s.name, new Set());
    names.get(s.name).add(doc);
    pages.set(key, { ...s, index, doc });
  });
  return [...pages.values()].map(s => ({
    ...s, label: s.name + (names.get(s.name).size > 1
      ? " · file " + ([...names.get(s.name)].indexOf(s.doc) + 1) : ""),
  }));
}

// Match only library metadata requests. Questions about PDF contents go to chat.
export function inventoryQuestion(query) {
  const q = query.toLowerCase().trim().replace(/[?.!]+$/, "").replace(/\s+/g, " ");
  return /^(?:(?:what|which) (?:are )?(?:(?:the )?(?:names|titles) of )?|(?:list|show)(?: me)? (?:the (?:names|titles) of )?|how many )(?:all )?(?:(?:the|my|these|uploaded|selected) )*(?:files|pdfs|documents)(?: (?:uploaded|selected|are selected|are uploaded|have i uploaded|did i upload|do i have|i uploaded|in my library))?$/.test(q);
}

export function inventoryText(rows, scope) {
  if (!Array.isArray(rows)) throw new Error("Unable to read the library.");
  const files = rows.filter(d => scope === "all" || (Array.isArray(scope) && scope.includes(d.id)));
  const counts = new Map();
  for (const d of files) counts.set(d.original_filename, (counts.get(d.original_filename) || 0) + 1);
  const heading = (scope === "all" ? "Uploaded PDFs" : "Selected PDFs") + " (" + files.length + ")";
  return [heading, ...files.map((d, i) => (i + 1) + ". " + d.original_filename +
    (counts.get(d.original_filename) > 1 ? " · " + d.id.slice(0, 8) : "") +
    (d.status === "PROCESSED" ? "" : " · " + d.status))].join("\n\n");
}
