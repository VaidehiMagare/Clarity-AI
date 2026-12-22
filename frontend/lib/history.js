import { request, sourceFromCitation } from "./api.js";

// The tab stores only an ID. The API determines which chats this account owns.
export function rememberChat(id) {
  try {
    if (id) sessionStorage.setItem("clarity.active", id);
    else sessionStorage.removeItem("clarity.active");
  } catch { /* Storage may be disabled. */ }
}

export function lastChat() {
  try { return sessionStorage.getItem("clarity.active"); }
  catch { return null; }
}

export async function historyList(sessionId, signal, get = request) {
  const rows = new Map();
  for (let offset = 0; ; offset += 100) {
    const page = await get("/conversations?limit=100&offset=" + offset, sessionId, { signal });
    const size = rows.size;
    for (const item of page) rows.set(item.id, item);
    if (page.length < 100) return [...rows.values()];
    if (rows.size === size) throw new Error("Could not load more conversations.");
  }
}

export function restoreChat(row) {
  const messages = [];
  for (let i = 0; i < row.messages.length; i += 2) {
    const question = row.messages[i], answer = row.messages[i + 1];
    if (question.role !== "USER" || answer?.role !== "ASSISTANT" ||
        question.position !== i + 1 || answer.position !== i + 2)
      throw new Error("Incomplete chat history. Try reloading.");
    messages.push({ q: question.content, text: answer.content, busy: false,
      sources: answer.citations.map(sourceFromCitation) });
  }
  const { mode, as_of, comparison_start, comparison_end } = row;
  return {
    title: row.title, messages, scope: row.document_ids === null ? "all" : row.document_ids,
    period: { mode, as_of, comparison_start, comparison_end },
    selection: messages.length ? { message: messages.at(-1), index: 0 } : null,
  };
}
