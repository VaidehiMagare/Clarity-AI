// Stored date settings describe previous answers. New questions use only the PDF picker.
export function chatBody(query, scope, selected) {
  if (!selected.length) return null;
  if (scope === "all") return { query };
  if (!Array.isArray(scope)) return null;
  const ids = selected.map(doc => doc.id).filter(id => scope.includes(id));
  if (!ids.length) return null;
  return { query, document_ids: ids, read_selected: true };
}
