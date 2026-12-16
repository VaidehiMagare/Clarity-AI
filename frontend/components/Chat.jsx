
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
  FileText,
  X,
} from "lucide-react";
import { IconButton } from "./Controls";
import { Wave, Logo } from "./Artwork";

export function Welcome({ person, docs, scope, ask, children, reset }) {
  const sample = docs.filter((d) => d.sections);
  const selected = docs.find((doc) => doc.id === scope);
  const prompts = selected
    ? (selected.prompts || []).map((text) => ({ text, id: selected.id }))
    : sample.map((d) => ({ text: d.prompts[0], id: d.id }));
  return (
    <section className="welcome">
      <Wave />
      <h1>
        Hello, <span>{person.split(" ")[0]}</span>
      </h1>
      <p>
        {selected && !selected.sections
          ? "This upload is a preview. Choose a sample PDF to try chat."
          : sample.length
            ? "What would you like to know about your documents?"
            : "Upload a PDF here or switch to Sample chat for demo answers."}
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
          {sample.length ? "Ask all sample documents" : "Upload PDF"}
        </button>
      )}
    </section>
  );
}

export function Composer({ docs, scope, select, upload, busy, ask, stop }) {
  const [question, setQuestion] = useState("");
  const [open, setOpen] = useState(false);
  const anchor = useRef(null);
  const field = useRef(null);
  const selected = docs.find((d) => d.id === scope);
  useEffect(() => {
    function outside(e) {
      if (!anchor.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);
  function submit() {
    if (!busy && question.trim() && docs.length) {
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
        aria-label="Ask a question"
        ref={field}
        rows={2}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder={
          docs.length
            ? "Ask a question about your documents…"
            : "Upload a PDF to get started"
        }
        disabled={!docs.length}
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
                {selected?.name || "All documents"}
              </span>
              <ChevronDown />
            </button>
            {open && (
              <div className="scopeList">
                <small>Ask questions about</small>
                {[{ id: "all", name: "All documents" }, ...docs].map((doc) => (
                  <button
                    type="button"
                    className="row"
                    key={doc.id}
                    onClick={() => {
                      select(doc.id);
                      setOpen(false);
                      field.current.focus();
                    }}
                  >
                    {doc.id === "all" ? <Layers /> : <FileText />}
                    <span className="ellipsis">{doc.name}</span>
                    {scope === doc.id && <Check />}
                  </button>
                ))}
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
            disabled={!question.trim() || !docs.length}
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
                  {part}
                  {!m.busy && m.sources[k] && (
                    <button
                      className="citeNo"
                      onClick={() => openSource(m, k)}
                      aria-label={"Citation " + (k + 1)}
                    >
                      {k + 1}
                    </button>
                  )}
                </p>
              ))}
              {m.busy && <span className="cursor" />}
            </div>
            {!m.busy && (
              <>
                <div className="citations">
                  {m.sources.map((s, k) => (
                    <button key={k} onClick={() => openSource(m, k)}>
                      <BookOpen />
                      {s.name} · p. {s.page}
                    </button>
                  ))}
                </div>
                <CopyAnswer text={m.text} />
              </>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}

export function Sources({ selection, close, choose }) {
  const list = selection?.message.sources || [];
  const active = useRef(null);
  useEffect(() => {
    active.current?.scrollIntoView({ block: "nearest" });
  }, [selection]);
  return (
    <aside className="sources">
      <header className="row between">
        <h2>Sources {list.length > 0 && <small>{list.length}</small>}</h2>
        <IconButton label="Close sources" onClick={close}>
          <X />
        </IconButton>
      </header>
      {!list.length ? (
        <div className="empty">
          <BookOpen />
          <strong>No citations yet</strong>
          <p>
            Ask a suggested question, then select a numbered citation to read
            the matching excerpt.
          </p>
        </div>
      ) : (
        <>
          <p>{selection.message.q}</p>
          {list.map((s, i) => (
            <button
              ref={i === selection.index ? active : null}
              key={i}
              onClick={() => choose(i)}
              className={"source " + (i === selection.index ? "active" : "")}
            >
              <span className="row">
                <span className="citeNo">{i + 1}</span>
                <span>{s.name}</span>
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
