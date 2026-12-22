import test from "node:test";
import assert from "node:assert/strict";
import { restoreChat, historyList } from "../lib/history.js";

const chat = { title: "Leave", mode: "AS_OF", as_of: "2024-06-01", document_ids: ["pdf"],
  messages: [
    { role: "USER", position: 1, content: "How many?" },
    { role: "ASSISTANT", position: 2, content: "20 days [2]", citations: [
      {source_id: 2, filename: "Leave.pdf", excerpt: "20 days", page_number: 3,
        version_number: 1, effective_from: "2024-01-01"}] },
  ] };
test("restore question, source number, version, scope and date", () => {
  const saved = restoreChat(chat);
  assert.equal(saved.period.as_of, chat.as_of);
  assert.deepEqual(saved.scope, ["pdf"]);
  assert.equal(saved.selection.message.q, "How many?");
  assert.deepEqual(saved.messages[0].sources[0], {id:2, name:"Leave.pdf", quote:"20 days",
    page:3, title:"Version 1 · 2024-01-01"});
});
test("empty selection stays empty", () => {
  assert.deepEqual(restoreChat({...chat, document_ids:[]}).scope, []);
  assert.equal(restoreChat({...chat, document_ids:null}).scope, "all");
});
test("fallback answers have no sources", () => {
  const copy = structuredClone(chat);
  copy.messages[1].citations = [];
  assert.deepEqual(restoreChat(copy).messages[0].sources, []);
});
test("a missing or misplaced reply cannot attach to the wrong question", () => {
  assert.throws(() => restoreChat({...chat, messages: chat.messages.slice(0,1)}));
  assert.throws(() => restoreChat({...chat, messages: chat.messages.toReversed()}));
});
test("pagination keeps unique conversations", async () => {
  const rows = await historyList("test", undefined, async (url, session) => {
    assert.equal(session, "test");
    if (url.endsWith("offset=0")) return Array.from({length:100}, (_,id) => ({id}));
    assert.ok(url.endsWith("offset=100"));
    return [{id:99}, {id:100}];
  });
  assert.equal(rows.length, 101);
});
