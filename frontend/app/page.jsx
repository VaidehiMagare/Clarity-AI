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
  // Files belong to the workspace. Each chat remembers its own question scope.
  const [docs, setDocs] = useState(samples);
  const uploadCounter = useRef(0);
  const [chats, setChats] = useState([blankChat("demo")]);
  const [activeId, setActiveId] = useState("demo");
  const active = chats.find((chat) => chat.id === activeId);
  const { scope, messages, selection } = active;
  const [filter, setFilter] = useState("");

  function blankChat(id) {
    return { id, title: "", scope: "all", messages: [], selection: null };
  }
  function titleOf(chat) {
    return chat.title || chat.messages[0]?.q || (chat.id === "demo" ? "Sample chat" : "New chat");
  }
  function updateField(key, value) {
    setChats((prev) => prev.map((chat) => {
      if (chat.id !== activeId) return chat;
      const next = typeof value === "function" ? value(chat[key]) : value;
      return { ...chat, [key]: next };
    }));
  }
  const setScope = (value) => updateField("scope", value);
  const setMessages = (value) => updateField("messages", value);
  const setSelection = (value) => updateField("selection", value);
  const [collapsed, collapse] = useState(false);
  const [mobile, openMobile] = useState(false);
  const [modal, setModal] = useState("");
  const [target, setTarget] = useState(null);

  const [drawer, setDrawer] = useState(false);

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
        setFilter("");
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [modal]);

  function close() {
    setModal("");
  }
  function switchChat(id) {
    if (busy) return;
    if (id === "new") {
      id = crypto.randomUUID();
      const next = blankChat(id);
      setChats((prev) => [next, ...prev]);
    }
    setActiveId(id);
    setFilter("");
    setDrawer(false);
    openMobile(false);
    newSession((n) => n + 1);
    close();
  }

  function deleteChat() {
    const remaining = chats.filter((chat) => chat.id !== target.id);
    if (!remaining.length) remaining.push(blankChat(crypto.randomUUID()));
    setChats(remaining);
    if (activeId === target.id) switchChat(remaining[0].id);
    close();
    setTarget(null);
  }

  function reset() {
    clearInterval(timer.current);
    setDocs(samples);
    setTarget(null);
    setChats([blankChat("demo")]);
    setActiveId("demo");
    setDrawer(false);
    setFilter("");
    openMobile(false);
    newSession((n) => n + 1);
    close();
    notify("");
  }

  // "all" includes future uploads. An array pins this chat to exact file IDs.
  const subset = scope === "all" ? ready : ready.filter((doc) => scope.includes(doc.id));

  function togglePdf(id) {
    const ids = subset.map((doc) => doc.id);
    setScope(ids.includes(id) ? ids.filter((key) => key !== id) : [...ids, id]);
  }

  function add(file) {
    close();
    setDrawer("files");
    const id = crypto.randomUUID();
    const number = ++uploadCounter.current;
    setDocs((prev) => {
      const name = file.name + " · Upload " + number;
      return [{ id, name, number, file, origin: activeId, status: "PENDING" }, ...prev];
    });
    // Update by file ID even when the user has switched chats.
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
    setChats((prev) => prev.map((chat) =>
      chat.scope === "all" ? chat : {
        ...chat, scope: chat.scope.filter((id) => id !== target.id),
      }
    ));
    setTarget(null);
    close();
    notify("PDF removed from all chats. Messages kept.");
  }
  function openSource(message, index) {
    setSelection({ message, index });
    setDrawer("sources");
  }
  function ask(q) {
    if (busy || !subset.length) return;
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
      select={setScope}
      togglePdf={togglePdf}
      subset={subset}
      docs={ready}
      upload={upload}
      busy={busy}
      ask={ask}
      stop={stop}
    />
  );
  const matches = chats.filter((chat) =>
    titleOf(chat).toLowerCase().includes(filter.trim().toLowerCase()),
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
              aria-label="Dismiss chats"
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
            <button className="primary" disabled={busy} onClick={() => switchChat("new")}>
              <SquarePen /> New chat
            </button>
            <div className="docHead row between">
              <h2>Chats <small>{chats.length}</small></h2>
              <Search size={16} aria-hidden="true" />
            </div>
            <input className="search" type="search" placeholder="Search chats"
              aria-label="Search chats" value={filter}
              onChange={(e) => setFilter(e.target.value)} />
            <nav className="documents chatList" aria-label="Conversations">
              {!matches.length && <p className="none">No matching chats.</p>}
              {matches.map((chat) => (
                <div key={chat.id} className={"doc row" + (chat.id === activeId ? " selected" : "")}>
                  <button className="fileBtn row" disabled={busy}
                    aria-current={chat.id === activeId ? "page" : undefined}
                    onClick={() => switchChat(chat.id)}>
                    <MessageSquareText size={17} />
                    <span className="ellipsis" title={titleOf(chat)}>{titleOf(chat)}</span>
                  </button>
                  {!busy && (
                    <IconButton label={"Manage " + titleOf(chat)} onClick={() => {
                      setTarget(chat);
                      setModal("manage");
                    }}>
                      <Ellipsis />
                    </IconButton>
                  )}
                </div>
              ))}
            </nav>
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
                  label="Open chats"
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
                {theme}
                <span className="divider" />
                <button className="row panelBtn" aria-label="Files"
                  aria-expanded={drawer === "files"}
                  onClick={() => setDrawer(drawer === "files" ? false : "files")}>
                  <Upload />
                  <span>Files ({docs.length})</span>
                </button>
                <button className="row panelBtn" aria-label="Sources"
                  aria-expanded={drawer === "sources"}
                  onClick={() => setDrawer(drawer === "sources" ? false : "sources")}>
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
                      docs={subset}
                      hasFiles={ready.length > 0}
                      ask={ask}
                      reset={() => ready.length ? setScope("all") : upload()}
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
                    aria-label="Dismiss panel"
                    onClick={() => setDrawer(false)}
                  />
                  {drawer === "files" ? (
                    <aside className="sources sharedFiles" aria-label="Shared files">
                      <header className="row between">
                        <h2>Files <small>{docs.length}</small></h2>
                        <IconButton label="Close files" onClick={() => setDrawer(false)}><X /></IconButton>
                      </header>
                      <p>Shared across all chats until reload. Tick PDFs to set this chat’s references. Numbers show upload order.</p>
                      <button className="primary" onClick={upload}><Upload /> Upload PDF</button>
                      <button className="secondary" aria-pressed={scope === "all"}
                        onClick={() => setScope("all")}>
                        {scope === "all" && <Check />} All documents
                      </button>
                      {!docs.length && <p>No files yet.</p>}
                      {docs.map((d) => (
                        <div className={"doc row" + (scope !== "all" && scope.includes(d.id) ? " selected" : "")} key={d.id}>
                          <input type="checkbox" className="pdfCheck"
                            aria-label={"Include " + d.name}
                            checked={subset.some((doc) => doc.id === d.id)}
                            disabled={d.status !== "PROCESSED"}
                            onChange={() => togglePdf(d.id)} />
                          <button className="fileBtn row" onClick={() => {
                            setTarget(d);
                            setModal("file");
                          }}>
                            <Pdf />
                            <span className="meta">
                              <b className="ellipsis" title={d.name}>{d.file?.name || d.name}</b>
                              <span className="row detail">
                                {d.file ? "Upload " + d.number : d.pages + " pages"}
                                <span className={"status " + d.status}>{d.status.toLowerCase()}</span>
                              </span>
                              {d.file && <small>{d.origin === activeId ? "Added here" : "Shared upload"}</small>}
                            </span>
                          </button>
                        </div>
                      ))}
                    </aside>
                  ) : (
                    <Sources selection={busy ? null : selection}
                      close={() => setDrawer(false)}
                      choose={(index) => openSource(selection.message, index)} />
                  )}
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
              {target.file && (
                <button className="secondary" onClick={() => {
                  const url = URL.createObjectURL(target.file);
                  window.open(url, "_blank", "noopener,noreferrer");
                  setTimeout(() => URL.revokeObjectURL(url), 60000);
                }}>Open original PDF</button>
              )}
              {target.sections && (
                <button className="secondary" onClick={() => {
                  setScope([target.id]);
                  setDrawer(false);
                  close();
                }}>Use only this sample in this chat</button>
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
                Remove {target.name} from all chats? Existing answers and citations
                stay in the conversation. Your original file stays on your device.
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
                  <strong>1. Open Files.</strong> All chats share one library.
                  Tick the PDFs for this chat, or use All documents to include future uploads too.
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

          {modal === "manage" && (
            <Dialog title="Manage chat" close={close}>
              <form onSubmit={(event) => {
                event.preventDefault();
                const title = event.currentTarget.elements.chatTitle.value.trim();
                if (!title) return;
                setChats((prev) => prev.map((c) => c.id === target.id ? { ...c, title } : c));
                close();
              }}>
                <input className="search" name="chatTitle" aria-label="Chat title"
                  required maxLength={80} defaultValue={titleOf(target).slice(0, 80)} />
                <button type="submit" className="secondary">Save name</button>
              </form>
              <button className="secondary danger" onClick={() => setModal("deleteChat")}>
                <Trash2 /> Delete chat
              </button>
            </Dialog>
          )}
          {modal === "deleteChat" && (
            <Dialog title="Delete chat?" close={close}>
              <p>Delete “{titleOf(target)}” and its messages? All PDFs will stay in Files.</p>
              <button className="primary red" onClick={deleteChat}>Confirm deletion</button>
            </Dialog>
          )}

          {modal === "reset" && (
            <Dialog title="Reset demo?" close={close}>
              <p>
                Clear all chats and local uploads, then restore the three sample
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
