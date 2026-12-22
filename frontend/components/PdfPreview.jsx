import { useEffect, useState } from "react";
import { request } from "../lib/api";
import { Dialog } from "./Controls";

export default function PdfPreview({ file, sessionId, close, expired }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const page = Number.isSafeInteger(file.page) && file.page > 0 ? file.page : 1;
  useEffect(() => {
    const abort = new AbortController();
    let objectUrl;
    request("/documents/" + file.id + "/content", sessionId, {
      pdf: true, signal: abort.signal,
    }).then(blob => {
      if (abort.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(e => {
      if (abort.signal.aborted) return;
      if (e.status === 401) expired("Session expired. Sign in again.");
      else setError(e.status === 404 ? "This PDF is no longer available." : e.message);
    });
    return () => {
      abort.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [file.id, sessionId, expired]);
  return (
    <Dialog title={file.name} close={close}>
      <div className="pdfPreview">
        {error ? <p role="alert">{error}</p> : !url ? <p role="status">Opening PDF…</p> : <>
          <div className="row between">
            <p>{file.page ? "Citation on page " + page : "Original PDF"}</p>
            <a href={url} download={file.name}>Download PDF</a>
          </div>
          <iframe title="Original PDF" src={url + "#page=" + page} />
        </>}
      </div>
    </Dialog>
  );
}
