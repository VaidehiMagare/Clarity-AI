
// CHATS AND CITATIONS

import { useState, useRef, useEffect } from "react";
import {
  Layers,
  ChevronDown,
  Check,
  ArrowUp,
  Paperclip,
  Square,
  ArrowUpRight,
  Copy,
  BookOpen,
  ChartNoAxesCombined,
  Map,
  X,
} from "lucide-react";
import { pageLinks } from "../lib/documentTools";
import { IconButton } from "./Controls";
import { Wave, Logo } from "./Artwork";

export function Welcome({ person, docs, hasFiles, ask, children, reset }) {
  const prompts = docs.length ? [
    { id: "review", text: "What are the main findings?" },
    { id: "roadmap", text: "Which dates or deadlines are mentioned?" },
    { id: "policy", text: "What actions are recommended?" },
  ] : [];
  return (
    <section className="welcome">
      <Wave />
      <h1>
        Hello, <span>{person.split(" ")[0]}</span>
      </h1>
      <p>
        {docs.length ? "What would you like to know about your documents?"
          : hasFiles ? "Select a PDF below to start asking questions." : "Upload a PDF to get started. Open Files to check processing."}
      </p>
      {children}
      {prompts.length > 0 ? (
        <div className="suggestions">
          {prompts.map(({ text, id }) => {
            const Icon =
              id === "review"
                ? ChartNoAxesCombined
                : id === "roadmap"
                  ? Map
                  : BookOpen;
            return (
              <button key={text} onClick={() => ask(text)}>
                <span className="row between">
                  <span className={"tile " + id}>
                    <Icon />
                  </span>
                  <ArrowUpRight className="diagonal" />
                </span>
                {text}
              </button>
            );
          })}
        </div>
      ) : (
        <button className="link" onClick={reset}>
          {hasFiles ? "Use all documents" : "Upload PDF"}
        </button>
      )}
    </section>
  );
}

export function Composer({ docs, scope, select, togglePdf, subset, upload, busy, ask, stop }) {
  const [question, setQuestion] = useState("");
  const [open, setOpen] = useState(false);
  const anchor = useRef(null);
  const field = useRef(null);
  const summary = scope === "all" ? "All documents"
    : subset.length === 0 ? "Choose PDFs"
    : subset.length === 1 ? subset[0].name : subset.length + " PDFs selected";
  useEffect(() => {
    function outside(e) {
      if (!anchor.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);
  function submit() {
    if (!busy && question.trim() && subset.length) {
      ask(question.trim());
      setQuestion("");
    }
  }
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <textarea
        maxLength={1000} aria-label="Ask a question"
        ref={field}
        rows={2}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder={
          docs.length
            ? (subset.length ? "Ask a question about your documents…" : "Select at least one PDF below")
            : "Upload a PDF to get started"
        }
        disabled={!subset.length}
        maxLength={1500}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
      />
      <div className="row between">
        <div className="row slim">
          <IconButton label="Attach PDF" onClick={upload}>
            <Paperclip />
          </IconButton>
          <span className="divider" />
          <div
            ref={anchor}
            className="scope"
            onKeyDown={(e) => {
              if (e.key === "Escape") setOpen(false);
            }}
          >
            <button
              className="row scopeButton"
              type="button"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              <Layers />
              <span className="ellipsis">
                {summary}
              </span>
              <ChevronDown />
            </button>
            {open && (
              <div className="scopeList" role="group" aria-label="PDF references">
                <div className="row between">
                  <small>{subset.length} of {docs.length} selected</small>
                  <button type="button" className="clearPdfs" onClick={() => select([])}>Clear</button>
                </div>
                <button type="button" className="row" aria-pressed={scope === "all"}
                  onClick={() => select("all")}>
                  <Layers /><span>All documents</span>{scope === "all" && <Check />}
                </button>
                {docs.map((doc) => (
                  <label className="row pdfOption" key={doc.id}>
                    <input type="checkbox" className="pdfCheck"
                      checked={subset.some((item) => item.id === doc.id)}
                      onChange={() => togglePdf(doc.id)} />
                    <span>{doc.name}</span>
                  </label>
                ))}
                <button type="button" className="donePdfs" disabled={!subset.length}
                  onClick={() => { setOpen(false); field.current.focus(); }}>Done</button>
              </div>
            )}
          </div>
        </div>
        {busy ? (
          <IconButton label="Stop answer" className="send" onClick={stop}>
            <Square size={16} fill="currentColor" />
          </IconButton>
        ) : (
          <button
            aria-label="Send question"
            className="send"
            disabled={!question.trim() || !subset.length}
          >
            <ArrowUp />
          </button>
        )}
      </div>
    </form>
  );
}

function CopyAnswer({ text }) {
  const [status, set] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      set("Copied");
    } catch {
      set("Select the answer and copy it manually.");
    }
    setTimeout(() => set(""), 2500);
  }
  return (
    <div className="row slim">
      <IconButton label="Copy answer" onClick={copy}>
        {status === "Copied" ? <Check /> : <Copy />}
      </IconButton>
      <small role="status">{status}</small>
    </div>
  );
}

export function Thread({ messages, openSource }) {
  const scroll = useRef(null);
  useEffect(() => {
    scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [messages]);
  return (
    <div ref={scroll} className="thread">
      <div className="threadInner">
        {messages.map((m, i) => (
          <article key={i}>
            <div className="question">{m.q}</div>
            <div className="row author">
              <Logo size={24} />
              ClarityAI
            </div>
            <div className="answer" aria-live="polite" aria-busy={m.busy}>
              {m.text.split("\n\n").map((part, k) => (
                <p key={k}>
                  {part.split(/(\[\d+\])/g).map((token, i) => {
                    if (m.busy || !/^\[\d+\]$/.test(token)) return token;
                    const id = Number(token.slice(1, -1));
                    const index = m.sources.findIndex(source => source.id === id);
                    return index < 0 ? token : (
                      <button key={i} className="citeNo" aria-label={"Citation " + id}
                        onClick={() => openSource(m, index)}>{id}</button>
                    );
                  })}
                </p>
              ))}
              {m.busy && <span className="cursor" />}
            </div>
            {!m.busy && (
              <>
                <div className="citations">
                  {pageLinks(m.sources).map((s, k) => (
                    <button key={k} onClick={() => openSource(m, s.index)}>
                      <BookOpen />
                      {s.label} · p. {s.page}
                    </button>
                  ))}
                </div>
                {m.inventory && <small>Live file list · excluded from saved chat history</small>}
                <CopyAnswer text={m.text} />
              </>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}

export function Sources({ selection, close, choose, preview }) {
  const list = selection?.message.sources || [];
  const pages = pageLinks(list);
  const current = list[selection?.index];
  const active = useRef(null);
  useEffect(() => {
    active.current?.scrollIntoView({ block: "nearest" });
  }, [selection]);
  return (
    <aside className="sources">
      <header className="row between">
        <h2>Sources {list.length > 0 && <small>{pages.length} {pages.length === 1 ? "page" : "pages"}</small>}</h2>
        <IconButton label="Close sources" onClick={close}>
          <X />
        </IconButton>
      </header>
      {!list.length ? (
        <div className="empty">
          <BookOpen />
          <strong>No citations yet</strong>
          <p>
            Ask a question, then select a numbered citation to read
            the matching excerpt.
          </p>
        </div>
      ) : (
        <>
          <p>{selection.message.q}</p>
          {current?.documentId && (
            <button className="secondary openOriginal" onClick={() => preview({
              id: current.documentId, name: current.name, page: current.page,
            })}>View PDF · page {current.page}</button>
          )}
          {list.map((s, i) => (
            <button
              ref={i === selection.index ? active : null}
              key={i}
              onClick={() => choose(i)}
              className={"source " + (i === selection.index ? "active" : "")}
            >
              <span className="row">
                <span className="citeNo">{s.id}</span>
                <span>{pages.find(p => p.documentId === s.documentId && p.page === s.page)?.label || s.name}</span>
              </span>
              <small>
                Page {s.page} · {s.title}
              </small>
              <q>{s.quote}</q>
            </button>
          ))}
        </>
      )}
    </aside>
  );
}
