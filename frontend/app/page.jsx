"use client";

import { useState, useEffect, useRef } from "react";
import {
  PanelLeft,
  PanelRight,
  Search,
  Upload,
  ChevronDown,
  Ellipsis,
  Trash2,
  MessageSquareText,
  SquarePen,
  CircleHelp,
  RotateCcw,
  LogOut,
  Check,
  Menu,
  X,
} from "lucide-react";
import { samples, answerQuestion } from "../lib/demo";
import { Logo, Pdf } from "../components/Artwork";
import {
  AccountScreen,
  Theme,
  Dialog,
  IconButton,
  Upload as UploadDialog,
} from "../components/Controls";
import { Composer, Welcome, Thread, Sources } from "../components/Chat";

export default function Workspace() {
  const [dark, setDark] = useState(false);
  const [user, setUser] = useState("Vaidehi Magare");
  const [docs, setDocs] = useState(samples);
  const [scope, setScope] = useState("all");
  const [filter, setFilter] = useState(null);
  const [collapsed, collapse] = useState(false);
  const [mobile, openMobile] = useState(false);
  const [modal, setModal] = useState("");
  const [target, setTarget] = useState(null);
  const [messages, setMessages] = useState([]);
  const [drawer, setDrawer] = useState(false);
  const [selection, setSelection] = useState(null);
  const [session, newSession] = useState(0);
  const [toast, notify] = useState("");
  const timer = useRef(null);
  const busy = messages.at(-1)?.busy;
  const ready = docs.filter((doc) => doc.status === "PROCESSED");

  useEffect(() => {
    try {
      setDark(localStorage.getItem("clarity-theme") === "dark");
    } catch {}
    return () => clearInterval(timer.current);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(id);
  }, [toast]);
  useEffect(() => {
    const escape = (e) => {
      if (e.key === "Escape" && !modal) {
        openMobile(false);
        setDrawer(false);
        setFilter(null);
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [modal]);

  function close() {
    setModal("");
  }
  function clearChat() {
    clearInterval(timer.current);
    setMessages([]);
    setSelection(null);
    setDrawer(false);
    newSession((n) => n + 1);
  }
  function reset() {
    clearChat();
    setDocs(samples);
    setScope("all");
    setFilter(null);
    openMobile(false);
    close();
    notify("");
  }
  function select(id) {
    setScope(id);
    openMobile(false);
    setFilter(null);
  }
  function add(file) {
    close();
    setFilter(null);
    collapse(false);
    if (window.matchMedia("(max-width: 960px)").matches) openMobile(true);
    const id = String(Date.now());
    setDocs((prev) => [{ id, name: file.name, status: "PENDING" }, ...prev]);
    // Keep no file contents. A final marker is just a preview check.
    function update(status) {
      setDocs((prev) =>
        prev.map((doc) => (doc.id === id ? { ...doc, status } : doc)),
      );
    }
    setTimeout(() => update("PROCESSING"), 600);
    setTimeout(async () => {
      try {
        update(
          (await file.slice(-2048).text()).includes("%%EOF")
            ? "PROCESSED"
            : "FAILED",
        );
      } catch {
        update("FAILED");
      }
    }, 2600);
    notify("PDF added locally. Processing is simulated.");
  }
  function remove() {
    setDocs((prev) => prev.filter((doc) => doc.id !== target.id));
    if (scope === target.id) setScope("all");
    clearChat();
    close();
    notify("Removed from this demo.");
  }
  function openSource(message, index) {
    setSelection({ message, index });
    setDrawer(true);
  }
  function ask(q) {
    if (busy) return;
    const subset =
      scope === "all" ? ready : ready.filter((d) => d.id === scope);
    const result = answerQuestion(q, subset);
    const reply = { q, ...result };
    setDrawer(false);
    setSelection({ message: reply, index: 0 });
    // Simulate streaming locally. There is no network request in this demo.
    setMessages((previous) => [
      ...previous,
      { q, text: "", sources: [], busy: true },
    ]);
    let length = 0;
    timer.current = setInterval(() => {
      length += 5;
      const done = length >= result.text.length;
      if (done) clearInterval(timer.current);
      const current = {
        ...reply,
        text: result.text.slice(0, length),
        busy: !done,
      };
      setMessages((prev) => [...prev.slice(0, -1), current]);
    }, 28);
  }
  function stop() {
    clearInterval(timer.current);
    setSelection(null);
    setDrawer(false);
    setMessages((prev) => [
      ...prev.slice(0, -1),
      {
        ...prev.at(-1),
        text: prev.at(-1).text + " … (stopped)",
        busy: false,
        sources: [],
      },
    ]);
  }
  const theme = <Theme dark={dark} setDark={setDark} />;
  const upload = () => setModal("upload");
  const help = () => setModal("help");
  const composer = (
    <Composer
      key={session}
      scope={scope}
      select={select}
      docs={ready}
      upload={upload}
      busy={busy}
      ask={ask}
      stop={stop}
    />
  );
  const matches = docs.filter((d) =>
    d.name.toLowerCase().includes((filter || "").toLowerCase()),
  );
  const initials = user
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("")
    .toUpperCase();
  return (
    <div className={"app" + (dark ? " dark" : "")}>
      {!user ? (
        <AccountScreen theme={theme} onEnter={setUser} />
      ) : (
        <>
          {mobile && (
            <button
              className="shade mobile"
              aria-label="Dismiss documents"
              onClick={() => openMobile(false)}
            />
          )}
          <aside
            className={
              "library" +
              (collapsed ? " collapsed" : "") +
              (mobile ? " visible" : "")
            }
          >
            <header className="row between">
              <div className="brand row">
                <Logo />
                ClarityAI
              </div>
              <IconButton
                label="Collapse sidebar"
                className="icon desktop"
                onClick={() => collapse(true)}
              >
                <PanelLeft />
              </IconButton>
              <IconButton
                label="Close sidebar"
                className="icon mobile"
                onClick={() => openMobile(false)}
              >
                <X />
              </IconButton>
            </header>
            <button className="primary" onClick={upload}>
              <Upload />
              Upload PDF
            </button>
            <div className="docHead row between">
              {filter === null ? (
                <h2>
                  Documents <small>{docs.length}</small>
                </h2>
              ) : (
                <input
                  className="search"
                  autoFocus
                  aria-label="Search documents"
                  placeholder="Search PDFs"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                />
              )}
              <IconButton
                label={filter === null ? "Search documents" : "Clear search"}
                onClick={() => setFilter(filter === null ? "" : null)}
              >
                {filter === null ? <Search /> : <X />}
              </IconButton>
            </div>
            <div className="documents">
              {!matches.length && (
                <p className="none">
                  {docs.length
                    ? "No matching PDFs."
                    : "Upload a PDF to get started."}
                </p>
              )}
              {matches.map((d) => (
                <div
                  key={d.id}
                  className={"doc row" + (scope === d.id ? " selected" : "")}
                >
                  <button
                    className="fileBtn row"
                    aria-pressed={d.id === scope}
                    onClick={() => {
                      if (d.status === "PROCESSED")
                        select(scope === d.id ? "all" : d.id);
                      else {
                        setTarget(d);
                        setModal("file");
                      }
                    }}
                  >
                    <Pdf />
                    <span className="meta">
                      <b className="ellipsis" title={d.name}>
                        {d.name}
                      </b>
                      <span className="row detail">
                        {d.pages ? d.pages + " pages" : "Local demo"}
                        <span className={"status " + d.status}>
                          {d.status === "PROCESSED"
                            ? "Processed"
                            : d.status.toLowerCase()}
                        </span>
                      </span>
                    </span>
                  </button>
                  <IconButton
                    label={"Options for " + d.name}
                    onClick={() => {
                      setTarget(d);
                      setModal("file");
                    }}
                  >
                    <Ellipsis />
                  </IconButton>
                </div>
              ))}
            </div>
            <button className="guide row" onClick={help}>
              <CircleHelp />
              How to use ClarityAI
            </button>
            <button className="account row" onClick={() => setModal("account")}>
              <span className="avatar">{initials}</span>
              <span className="meta">
                <b className="ellipsis">{user}</b>
                <small>Personal workspace</small>
              </span>
              <ChevronDown />
            </button>
          </aside>
          <section className="workspace">
            <header className="top row between">
              <div className="row title">
                <IconButton
                  label="Open documents"
                  className="icon mobile"
                  onClick={() => {
                    openMobile(true);
                    setDrawer(false);
                  }}
                >
                  <Menu />
                </IconButton>
                {collapsed && (
                  <IconButton
                    label="Expand sidebar"
                    className="icon desktop"
                    onClick={() => collapse(false)}
                  >
                    <PanelLeft />
                  </IconButton>
                )}
                <MessageSquareText className="desktop" />
                <h2>Document chat</h2>
                <button className="badge" onClick={help}>
                  Demo
                </button>
              </div>
              <div className="row toolbar">
                {messages.length > 0 && (
                  <IconButton label="New chat" onClick={() => setModal("new")}>
                    <SquarePen />
                  </IconButton>
                )}
                {theme}
                <span className="divider" />
                <button
                  className="row panelBtn"
                  aria-label="Sources"
                  aria-expanded={drawer}
                  onClick={() => setDrawer(!drawer)}
                >
                  <PanelRight />
                  <span>Sources</span>
                </button>
              </div>
            </header>
            <div className="body">
              <main className="chat">
                {!messages.length ? (
                  <div className="home">
                    <Welcome
                      person={user}
                      docs={ready}
                      scope={scope}
                      ask={ask}
                      reset={() =>
                        ready.some((d) => d.sections)
                          ? select("all")
                          : setModal("reset")
                      }
                    >
                      {composer}
                    </Welcome>
                  </div>
                ) : (
                  <>
                    <Thread messages={messages} openSource={openSource} />
                    <div className="reply">{composer}</div>
                  </>
                )}
                <footer>Demo mode · Answers use sample documents only.</footer>
              </main>
              {drawer && (
                <>
                  <button
                    className="shade drawerShade"
                    aria-label="Dismiss sources"
                    onClick={() => setDrawer(false)}
                  />
                  <Sources
                    selection={busy ? null : selection}
                    close={() => setDrawer(false)}
                    choose={(index) => openSource(selection.message, index)}
                  />
                </>
              )}
            </div>
          </section>
          {modal === "upload" && (
            <UploadDialog documents={docs} add={add} close={close} />
          )}
          {modal === "file" && (
            <Dialog title="Document details" close={close}>
              <div className="row filename">
                <Pdf />
                {target.name}
              </div>
              <p>
                {target.pages
                  ? target.pages + " pages · Sample PDF"
                  : docs.find((d) => d.id === target.id)?.status === "FAILED"
                    ? "This PDF looks incomplete. Remove it and try another file."
                    : "Local upload. Processing is simulated. The demo can’t read the contents of your PDF."}
              </p>
              {target.sections && (
                <button
                  className="secondary"
                  onClick={() => {
                    select(target.id);
                    clearChat();
                    close();
                  }}
                >
                  <MessageSquareText />
                  Start chat with this PDF
                </button>
              )}
              <button
                className="secondary danger"
                onClick={() => setModal("delete")}
              >
                <Trash2 />
                Remove PDF
              </button>
            </Dialog>
          )}
          {modal === "delete" && (
            <Dialog title="Remove this PDF?" close={close}>
              <p>
                Remove {target.name} from this demo and clear the current chat?
                Your original file stays on your device.
              </p>
              <div className="row">
                <button className="secondary" onClick={close}>
                  Cancel
                </button>
                <button className="primary red" onClick={remove}>
                  Remove
                </button>
              </div>
            </Dialog>
          )}
          {modal === "help" && (
            <Dialog title="Explore ClarityAI" close={close}>
              <div className="instructions">
                <p>
                  <strong>1. Choose a document.</strong> Select a PDF in the
                  sidebar or keep All documents to search all three samples.
                </p>
                <p>
                  <strong>2. Ask a question.</strong> Try a suggestion or ask
                  “How much did revenue grow?” Press Enter to send or Shift +
                  Enter for a new line.
                </p>
                <p>
                  <strong>3. Check the source.</strong> Select a citation to
                  read its page excerpt. Try “Who won the World Cup?” for the
                  fallback.
                </p>
                <p>
                  Demo mode uses fictional excerpts and scripted responses.
                  Uploads stay on this device and disappear on reload.
                </p>
              </div>
              <button className="secondary" onClick={() => setModal("reset")}>
                <RotateCcw />
                Reset demo
              </button>
            </Dialog>
          )}
          {modal === "new" && (
            <Dialog title="Start a new chat?" close={close}>
              <p>
                This clears the conversation. Your document selection will stay
                the same.
              </p>
              <div className="row">
                <button className="secondary" onClick={close}>
                  Cancel
                </button>
                <button
                  className="primary"
                  onClick={() => {
                    clearChat();
                    close();
                  }}
                >
                  Start new chat
                </button>
              </div>
            </Dialog>
          )}
          {modal === "reset" && (
            <Dialog title="Reset demo?" close={close}>
              <p>
                Clear this chat and local uploads, then restore the three sample
                PDFs.
              </p>
              <div className="row">
                <button className="secondary" onClick={close}>
                  Cancel
                </button>
                <button className="primary" onClick={reset}>
                  Reset
                </button>
              </div>
            </Dialog>
          )}
          {modal === "account" && (
            <Dialog title={user} close={close}>
              <p>Personal workspace · Demo mode</p>
              <button className="secondary" onClick={() => setModal("reset")}>
                <RotateCcw />
                Reset demo
              </button>
              <button
                className="secondary"
                onClick={() => {
                  reset();
                  setUser("");
                }}
              >
                <LogOut />
                Sign out of demo
              </button>
            </Dialog>
          )}
          {toast && (
            <div role="status" className="toast">
              <Check />
              {toast}
            </div>
          )}
        </>
      )}
    </div>
  );
}
