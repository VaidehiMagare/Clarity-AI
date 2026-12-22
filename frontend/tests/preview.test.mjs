import test from "node:test";
import assert from "node:assert/strict";
import { request, sourceFromCitation } from "../lib/api.js";
import { restoreChat } from "../lib/history.js";

test("preview uses the current session and returns PDF bytes", async t => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/documents/123/content");
    assert.equal(options.headers["X-Clarity-Session"], "session");
    assert.equal(options.headers.Accept, "application/pdf");
    return new Response("%PDF-test", {headers: {"content-type":"application/pdf"}});
  });
  const blob = await request("/documents/123/content", "session", {pdf:true});
  assert.equal(await blob.text(), "%PDF-test");
});
test("reject unexpected content", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response("<html>"));
  await assert.rejects(request("/documents/123/content", "session", {pdf:true}), /Unexpected PDF/);
});
test("saved citations retain document identity even for duplicate filenames", () => {
  const citations = ["one","two"].map(document_id => ({
    document_id, filename:"policy.pdf", page_number:2, source_id:1,
  }));
  assert.equal(sourceFromCitation(citations[0]).documentId, "one");
  const chat = restoreChat({messages:[
    {position:1, role:"USER", content:"Hi"},
    {position:2, role:"ASSISTANT", content:"Answer", citations},
  ]});
  assert.equal(chat.messages[0].sources[1].documentId, "two");
});
