import { useState, useEffect } from "react";
import { request } from "../lib/api";

export default function VersionForm({ doc, docs, sessionId, handle }) {
  const path = "/documents/" + doc.id + "/version";
  const [version, setVersion] = useState(undefined);
  const [kind, setKind] = useState("ORIGINAL");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    const ac = new AbortController();
    request(path, sessionId, { signal: ac.signal }).then(setVersion).catch(e => {
      if (e.status === 404) setVersion(null);
      else handle(e, setError);
    });
    return () => ac.abort();
  }, [path, sessionId]);

  async function save(e) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const body = { update_type: kind, effective_from: form.get("start") };
    if (kind !== "ORIGINAL") body.previous_document_id = form.get("previous");
    if (form.get("end")) body.effective_to = form.get("end");
    setPending(true);
    setError("");
    try { setVersion(await request(path, sessionId, { body })); }
    catch (e) { handle(e, setError); }
    finally { setPending(false); }
  }

  if (version === undefined) return <p>{error || "Checking version…"}</p>;
  if (version) return <p>Version {version.version_number} · {version.update_type} · Effective {version.effective_from}
    {version.effective_to && " through " + version.effective_to}</p>;

  return <details>
    <summary>Register a policy version</summary>
    <form className="versionForm" onSubmit={save}>
      <p>Linked versions cannot be deleted individually. Check the dates and predecessor before saving.</p>
      <label>Update type
        <select value={kind} onChange={e => setKind(e.target.value)}>
          <option value="ORIGINAL">Original</option>
          <option value="REPLACEMENT">Replacement</option>
          <option value="AMENDMENT">Amendment</option>
        </select>
      </label>
      {kind !== "ORIGINAL" && <label>Previous version
        <select name="previous" required defaultValue="">
          <option value="">Select PDF</option>
          {docs.filter(d => d.id !== doc.id).map(d =>
            <option value={d.id} key={d.id}>{d.name} · {d.id.slice(0,8)}</option>)}
        </select>
      </label>}
      <label>Effective from <input name="start" type="date" required /></label>
      <label>Effective to (optional) <input name="end" type="date" /></label>
      {error && <p role="alert">{error}</p>}
      <button disabled={pending} className="primary">Register version</button>
    </form>
  </details>;
}
