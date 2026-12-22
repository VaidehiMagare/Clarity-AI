export async function request(path, sessionId, { body, method, signal, stream, pdf } = {}) {
  const headers = { Accept: pdf ? "application/pdf" : stream ? "text/event-stream" : "application/json" };
  headers["X-Clarity-Client"] = "web";
  if (sessionId) headers["X-Clarity-Session"] = sessionId;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const response = await fetch("/api" + path, {
    method: method || (body ? "POST" : "GET"),
    headers, body, signal, cache: "no-store", credentials: "same-origin",
  });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    const retry = Number(response.headers.get("Retry-After"));
    let message = typeof detail === "string" ? detail : detail?.[0]?.msg;
    if (response.status === 429 && retry > 0)
      message = "Too many requests. Try again in " + retry + " seconds.";
    throw Object.assign(new Error(message || "Request failed (" + response.status + ")."), {
      status: response.status,
    });
  }
  if (pdf) {
    if (response.headers.get("content-type")?.split(";")[0] !== "application/pdf")
      throw new Error("Unexpected PDF response.");
    return response.blob();
  }
  if (stream) {
    if (!response.headers.get("content-type")?.startsWith("text/event-stream"))
      throw new Error("The server did not return a chat stream.");
    return response.body;
  }
  return response.status === 204 ? null : response.json();
}

export async function signIn(email, password) {
  await request("/auth/login", null, { body: { email, password } });
  return restoreSession();
}

export async function restoreSession(signal) {
  const profile = await request("/auth/me", null, { signal });
  return { name: profile.full_name, sessionId: profile.session, expiresAt: profile.expiresAt };
}

// A network read may contain partial frames, split Unicode or several events.
export async function readAnswer(body, onText) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", text = "", sources;
  try {
    for (;;) {
      const next = await reader.read();
      if (next.done) throw new Error("Stream ended early. Please retry.");
      buffer += next.value;
      let end;
      while ((end = /\r?\n\r?\n/.exec(buffer))) {
        const lines = buffer.slice(0, end.index).split(/\r?\n/);
        buffer = buffer.slice(end.index + end[0].length);
        const event = lines.find(l => l.startsWith("event:"))?.slice(6).trim();
        if (!event || event === "status") continue;
        const data = JSON.parse(lines.filter(l => l.startsWith("data:"))
          .map(l => l.slice(5)).join("\n"));
        if (event === "error") throw new Error(data.message || "Generation failed.");
        if (event === "delta") {
          text += data.text;
          onText(text);
        }
        if (event === "citations") {
          sources = data.citations.map(sourceFromCitation);
        }
        if (event === "done") {
          if (!text || !sources || (data.has_answer && !sources.length))
            throw new Error("Incomplete answer. Try again.");
          return { text, sources };
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
export async function checkFile(file) {
  if (
    !/\.pdf$/i.test(file.name) ||
    (file.type && file.type !== "application/pdf")
  )
    return "Choose a PDF file.";
  if (file.size > 10 * 1024 * 1024)
    return "This file exceeds the 10 MB limit.";
  if ((await file.slice(0, 5).text()) !== "%PDF-")
    return "The file has no PDF header. Try another PDF.";
  return "";
}

export function sourceFromCitation(c) {
  return {
    ...(c.document_id ? { documentId: c.document_id } : {}),
    id: c.source_id, name: c.filename, page: c.page_number, quote: c.excerpt,
    title: c.version_number ? "Version " + c.version_number +
      (c.effective_from ? " · " + c.effective_from : "") : "Excerpt",
  };
}
