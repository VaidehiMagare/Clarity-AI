import test from "node:test";
import assert from "node:assert/strict";
import { readAnswer, request } from "../lib/api.js";

function stream(text) {
  return new ReadableStream({
    start(controller) {
      for (const b of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(b));
      controller.close();
    },
  });
}

function event(name, data) {
  return "event: " + name + "\r\ndata: " + JSON.stringify(data) + "\r\n\r\n";
}

test("split UTF-8, heartbeat, citation ID and excerpt survive byte boundaries", async () => {
  const data = event("status", {}) + ": heartbeat\n\n" +
    event("delta", { text: "नमस्कार " }) + event("delta", { text: "[3]" }) +
    event("citations", { citations: [{ source_id: 3, page_number: 2, excerpt: "proof" }] }) +
    event("done", { has_answer: true });
  const updates = [];
  const result = await readAnswer(stream(data), t => updates.push(t));
  assert.deepEqual(updates, ["नमस्कार ", "नमस्कार [3]"]);
  assert.equal(result.sources[0].id, 3);
  assert.equal(result.sources[0].quote, "proof");
});

test("truncated stream fails", async () => {
  await assert.rejects(readAnswer(stream(event("delta", {text:"partial"})), () => {}), /ended early/);
});

test("provider error is surfaced", async () => {
  await assert.rejects(readAnswer(stream(event("error", {message:"Timed out"})), () => {}), /Timed out/);
});

test("fallback permits empty citations", async () => {
  const data = event("delta",{text:"No evidence"}) + event("citations",{citations:[]}) +
    event("done",{has_answer:false});
  assert.deepEqual(await readAnswer(stream(data), () => {}), {text:"No evidence", sources:[]});
});

test("retry delay from HTTP 429 is displayed", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response("{}", { status:429, headers:{"Retry-After":"18"} }));
  await assert.rejects(request("/search","test"), /18 seconds/);
});
