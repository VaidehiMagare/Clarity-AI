import test from "node:test";
import assert from "node:assert/strict";
import { chatBody } from "../lib/chatBody.js";
import { restoreChat } from "../lib/history.js";

const files = [{id:"old"}, {id:"new"}, {id:"other"}];

test("All documents uses the API default", () => {
  assert.deepEqual(chatBody("Leave?", "all", files), {query:"Leave?"});
});

test("one or more selected documents stay within scope", () => {
  for (const ids of [["old"], ["old","new"]]) {
    assert.deepEqual(chatBody("Leave?", ids, files), {
      query:"Leave?", document_ids:ids, read_selected:true,
    });
  }
});

test("empty and unavailable selections never expand to the library", () => {
  assert.equal(chatBody("Leave?", [], files), null);
  assert.equal(chatBody("Leave?", ["deleted"], files), null);
  assert.equal(chatBody("Leave?", "all", []), null);
});

test("old history restores PDFs without applying the previous date mode", () => {
  for (const mode of ["AS_OF", "COMPARE"]) {
    const chat = restoreChat({mode, messages:[], document_ids:["old"],
      as_of:"2026-12-22", comparison_start:"2024-01-01", comparison_end:"2026-01-01"});
    assert.deepEqual(chatBody("Leave?", chat.scope, files), {
      query:"Leave?", document_ids:["old"], read_selected:true,
    });
  }
});
