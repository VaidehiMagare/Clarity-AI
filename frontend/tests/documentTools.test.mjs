import test from "node:test";
import assert from "node:assert/strict";
import { pageLinks, inventoryText, inventoryQuestion } from "../lib/documentTools.js";
const a = { documentId: "abc", page: 1, name: "Resume.pdf" };
test("one button per PDF page keeps original excerpt offsets", () => {
  const rows = [a, a, {...a, page:2}, {...a, documentId:"def"}];
  const links = pageLinks(rows);
  assert.deepEqual(links.map(s => s.index), [0,2,3]);
  assert.notEqual(links[0].label, links[2].label);
  assert.equal(rows.length, 4);
});
test("legacy rows without identity stay separate", () => {
  assert.equal(pageLinks([{name:"X"}, {name:"X"}]).length, 2);
});
test("inventory wording excludes content questions", () => {
  for (const q of ["what are the titles of the files uploaded", "How many PDFs have I uploaded?", "List my documents"])
    assert.ok(inventoryQuestion(q));
  for (const q of ["How many files are cited in the report?", "What skills are in my PDF?"])
    assert.ok(!inventoryQuestion(q));
});
test("inventory respects exact selection and duplicate names", () => {
  const rows = ["abc", "def"].map(id => ({ id, original_filename:"Resume.pdf", status:"PROCESSED" }));
  assert.match(inventoryText(rows,"all"), /def/);
  assert.match(inventoryText(rows,["abc"]), /PDFs \(1\)/);
  assert.doesNotMatch(inventoryText(rows,[]), /Resume/);
});
