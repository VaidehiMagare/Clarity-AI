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
  LogOut,
  Check,
  Menu,
  X,
} from "lucide-react";
import { request, readAnswer, restoreSession } from "../lib/api";
import { historyList, restoreChat, rememberChat, lastChat } from "../lib/history";
import PdfPreview from "../components/PdfPreview";
import VersionForm from "../components/VersionForm";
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
  const [auth, setAuth] = useState(null);
  const [notice, setNotice] = useState("");
  const theme = <Theme dark={dark} setDark={setDark} />;
  useEffect(() => {
    try { setDark(localStorage.getItem("clarity-theme") === "dark"); } catch {}
  }, []);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const ac = new AbortController();
    restoreSession(ac.signal).then(profile => {
      if (!ac.signal.aborted) setAuth(profile);
    }).catch(e => {
      if (!ac.signal.aborted && e.status !== 401) setNotice(e.message);
    }).finally(() => { if (!ac.signal.aborted) setLoading(false); });
    return () => ac.abort();
  }, []);

  async function signOut(reason = "") {
    setAuth(null);
    setNotice(reason);
    if (reason) return;
    setLoading(true);
    try {
      rememberChat(null);
      await request("/auth/logout", auth.sessionId, { method: "POST" });
    } catch (error) {
      setNotice(error.status === 401 ? "Session changed. Reload to check your account."
        : "Could not confirm sign-out. Clear site cookies before leaving this device.");
    } finally { setLoading(false); }
  }

  useEffect(() => {
    if (!auth) return;
    const check = () => {
      if (Date.now() >= auth.expiresAt) signOut("Session expired. Sign in again.");
    };
    const id = setTimeout(check, Math.max(0, auth.expiresAt - Date.now()) + 100);
    window.addEventListener("focus", check);
    return () => { clearTimeout(id); window.removeEventListener("focus", check); };
  }, [auth]);
  if (loading) return <div className={"app" + (dark ? " dark" : "")}>
    <main className="auth" role="status">Checking session…</main>
  </div>;
  if (auth) return <Library user={auth.name} sessionId={auth.sessionId} dark={dark} theme={theme} signOut={signOut} />;
  return <div className={"app" + (dark ? " dark" : "")}>
    <AccountScreen theme={theme} notice={notice} onEnter={setAuth} />
  </div>;
}

function Library({ user, sessionId, theme, dark, signOut }) {
  const [docs, setDocs] = useState([]);
  const [refresh, reload] = useState(0);
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState("");
  const [chats, setChats] = useState([blankChat("first")]);
  const [activeId, setActiveId] = useState("first");
  const active = chats.find((chat) => chat.id === activeId);
  const { scope, messages, selection } = active;
  const [filter, setFilter] = useState("");

  function blankChat(id) {
    return { id, title: "", scope: "all", period: { mode: "CURRENT" }, messages: [], selection: null };
  }
  function titleOf(chat) {
    return chat.title || chat.messages[0]?.q || "New chat";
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

  const [preview, setPreview] = useState(null);
  const [drawer, setDrawer] = useState(false);

  const [session, newSession] = useState(0);
  const [toast, notify] = useState("");
  const controller = useRef(null);
  const [listing, setListing] = useState(true);
  const [historyError, historyFailed] = useState("");
  const [attempt, retryHistory] = useState(0);
  const [editing, setEditing] = useState(false);
  const loading = listing || active.unloaded;
  const busy = loading || editing || messages.at(-1)?.busy;

  useEffect(() => {
    const ac = new AbortController();
    if (!listing) return;
    historyList(sessionId, ac.signal).then(rows => {
      if (ac.signal.aborted) return;
      const saved = rows.map(row => ({ ...blankChat(row.id), title: row.title,
        remoteId: row.id, unloaded: true }));
      const previous = saved.find(c => c.id === lastChat());
      setChats(previous ? saved : [blankChat("first"), ...saved]);
      setActiveId(previous?.id ?? "first");
      setListing(false);
    }).catch(e => { if (!ac.signal.aborted) handle(e, historyFailed); });
    return () => ac.abort();
  }, [sessionId, listing, attempt]);

  useEffect(() => {
    if (listing) return;
    rememberChat(active.remoteId);
    if (!active.unloaded) return;
    const ac = new AbortController();
    request("/conversations/" + active.remoteId, sessionId, { signal: ac.signal })
      .then(restoreChat).then(detail => {
        if (!ac.signal.aborted)
          setChats(rows => rows.map(c => c.id === activeId ? { ...c, ...detail, unloaded: false } : c));
      }).catch(e => {
        if (!ac.signal.aborted) handle(e, historyFailed);
      });
    return () => ac.abort();
  }, [sessionId, activeId, active.remoteId, active.unloaded, listing, attempt]);
  const ready = docs.filter((doc) => doc.status === "PROCESSED");
  const period = active.period;
  const setPeriod = value => updateField("period", value);

  function handle(error, display) {
    if (error.status === 401) signOut("Session expired. Sign in again.");
    else if (error.name !== "AbortError") display(error.message);
  }

  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    const abort = new AbortController();
    let id;
    async function load() {
      try {
        const result = await request("/documents", sessionId, { signal: abort.signal });
        if (abort.signal.aborted) return;
        const rows = Array.isArray(result) ? result : result.documents ?? result.items;
        if (!Array.isArray(rows)) throw new Error("Unexpected library response.");
        setProblem("");
        setDocs(rows.map(d => ({ ...d, name: d.original_filename, pages: d.page_count })));
        if (rows.some(d => ["PROCESSING", "PENDING"].includes(d.status)))
          id = setTimeout(load, 2500);
      } catch (e) {
        if (!abort.signal.aborted) handle(e, setProblem);
      }
    }
    load();
    return () => { clearTimeout(id); abort.abort(); };
  }, [sessionId, refresh]);

  useEffect(() => {
    setFailure("");
  }, [modal]);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(id);
  }, [toast]);
  useEffect(() => {
    const escape = (e) => {
      if (e.key === "Escape" && !modal && !preview) {
        openMobile(false);
        setDrawer(false);
        setFilter("");
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [modal, preview]);

  function close() {
    setModal("");
  }
  function switchChat(id, force = false) {
    if (busy && !force) return;
    if (id === "new") {
      id = crypto.randomUUID();
      const next = blankChat(id);
      setChats(prev => [next, ...prev.filter(c => c.remoteId)]);
    }
    setActiveId(id);
    setFilter("");
    setDrawer(false);
    openMobile(false);
    newSession((n) => n + 1);
    close();
  }

  async function manageChat(title) {
    if (busy) return;
    setEditing(true);
    setFailure("");
    try {
      if (target.remoteId) {
        await request("/conversations/" + target.remoteId, sessionId,
          title ? { method: "PATCH", body: { title } } : { method: "DELETE" });
      }
      if (title) {
        setChats(rows => rows.map(c => c.id === target.id ? { ...c, title } : c));
      } else {
        const remaining = chats.filter(c => c.id !== target.id);
        if (!remaining.length) remaining.push(blankChat(crypto.randomUUID()));
        setChats(remaining);
        if (activeId === target.id) switchChat(remaining[0].id, true);
      }
      close();
      setTarget(null);
    } catch (e) {
      handle(e, setFailure);
    } finally {
      setEditing(false);
    }
  }

  // "all" includes future uploads. An array pins this chat to exact file IDs.
  const subset = scope === "all" ? ready : ready.filter((doc) => scope.includes(doc.id));

  function togglePdf(id) {
    const ids = subset.map((doc) => doc.id);
    setScope(ids.includes(id) ? ids.filter((key) => key !== id) : [...ids, id]);
  }

  async function add(file) {
    if (saving) return;
    setSaving(true);
    try {
      const body = new FormData();
      body.append("file", file);
      await request("/documents/upload", sessionId, { body });
      close();
      setDrawer("files");
      reload(n => n + 1);
      notify("Uploaded. Processing your PDF…");
    } catch (e) { handle(e, setFailure); }
    finally { setSaving(false); }
  }
  async function remove() {
    if (saving) return;
    setSaving(true);
    try {
      await request("/documents/" + target.id, sessionId, { method: "DELETE" });
    } catch (e) { handle(e, setFailure); return; }
    finally { setSaving(false); }
    reload(n => n + 1);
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
  async function ask(q) {
    if (busy || controller.current || !subset.length) return;
    const ids = subset.map(d => d.id);
    if (period.mode === "AS_OF" && !period.as_of) return notify("Choose a historical date.");
    if (period.mode === "COMPARE" && ids.length < 2)
      return notify("Select at least two specific PDFs in Files for comparison.");
    if (period.comparison_start && period.comparison_end && period.comparison_start > period.comparison_end)
      return notify("Choose a start date before the end date.");
    const body = { query: q, ...Object.fromEntries(Object.entries(period).filter(([,v]) => v)) };
    if (scope !== "all" || period.mode === "COMPARE") body.document_ids = ids;
    if (scope !== "all" && period.mode === "CURRENT") body.read_selected = true;
    const abort = new AbortController();
    controller.current = abort;
    setDrawer(false);
    setSelection(null);
    const reply = { q, text: "Finding relevant passages…", busy: true, sources: [] };
    setMessages(prev => [...prev, reply]);
    function replace(fields) {
      if (controller.current === abort)
        setMessages(prev => [...prev.slice(0, -1), { ...reply, ...fields }]);
    }
    try {
      let remoteId = active.remoteId;
      if (!remoteId) {
        const created = await request("/conversations", sessionId, {
          body: active.title ? { title: active.title } : {}, signal: abort.signal,
        });
        if (controller.current !== abort) return;
        remoteId = created.id;
        updateField("remoteId", remoteId);
      }
      body.conversation_id = remoteId;
      const stream = await request("/chat/stream", sessionId, { body, signal: abort.signal, stream: true });
      const result = await readAnswer(stream, text => replace({ text }));
      if (controller.current !== abort) return;
      const message = { q, ...result, busy: false };
      replace(message);
      setChats(rows => {
        const current = rows.find(c => c.id === activeId);
        const title = !current.title || current.title === "New chat"
          ? Array.from(q.trim().split(/\s+/).join(" ")).slice(0, 80).join("") : current.title;
        return [{ ...current, title }, ...rows.filter(c => c.id !== activeId)];
      });
      setSelection({ message, index: 0 });
    } catch (e) {
      if (controller.current === abort)
        handle(e, text => replace({ text, busy: false }));
    } finally {
      if (controller.current === abort) controller.current = null;
    }
  }
  function stop() {
    controller.current?.abort();
    controller.current = null;
    setMessages(prev => [...prev.slice(0,-1), { ...prev.at(-1), text: "Answer stopped.", busy: false }]);
  }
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
                  Help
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
                <div className="period">
                  <select aria-label="Policy mode" value={period.mode} disabled={busy}
                    onChange={e => setPeriod({ mode: e.target.value })}>
                    <option value="CURRENT">{scope === "all" ? "Current" : "Selected PDFs"}</option>
                    <option value="AS_OF">As of date</option>
                    <option value="COMPARE">Compare PDFs</option>
                  </select>
                  {scope !== "all" && period.mode === "CURRENT" && (
                    <span>Reading selected files as written, including older versions.</span>
                  )}
                  {(period.mode === "AS_OF" ? ["as_of"] : period.mode === "COMPARE" ?
                    ["comparison_start", "comparison_end"] : []).map(key => (
                    <label key={key}>{key === "as_of" ? "On" : key.endsWith("start") ? "From" : "To"}
                      <input type="date" disabled={busy} value={period[key] || ""}
                        onChange={e => setPeriod({ ...period, [key]: e.target.value })} />
                    </label>
                  ))}
                  {scope !== "all" && period.mode === "AS_OF" && (
                    <button className="readSelected" disabled={busy} onClick={() => setPeriod({ mode: "CURRENT" })}
                      title="Clear the date filter and read the selected files as written">
                      Read selected PDFs without date filter
                    </button>
                  )}
                  {problem && <button onClick={() => reload(n => n+1)}>{problem} Retry</button>}
                </div>
                {loading ? (
                  <div className="home" role="status">
                    {historyError ? <>
                      <p>{historyError}</p>
                      <button className="secondary" onClick={() => {
                        historyFailed("");
                        retryHistory(n => n + 1);
                      }}>Retry history</button>
                      {!listing && <button className="secondary" onClick={() => {
                        rememberChat(null);
                        historyFailed("");
                        setListing(true);
                      }}>Back to chats</button>}
                    </> : "Loading conversations…"}
                  </div>
                ) : !messages.length ? (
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
                <footer>Questions and excerpts go to Groq. Chats are saved to your account.</footer>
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
                      <p>Select PDFs for this chat. All documents includes future uploads.</p>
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
                              <b className="ellipsis" title={d.name}>{d.name}</b>
                              <span className="row detail">
                                {d.pages ? d.pages + " pp." : "PDF"}
                                <span className={"status " + d.status}>{d.status.toLowerCase()}</span>
                              </span>
                              <small>{new Date(d.created_at).toLocaleString()}</small>
                            </span>
                          </button>
                        </div>
                      ))}
                    </aside>
                  ) : (
                    <Sources preview={setPreview} selection={busy ? null : selection}
                      close={() => setDrawer(false)}
                      choose={(index) => openSource(selection.message, index)} />
                  )}
                </>
              )}
            </div>
          </section>
          {preview && <PdfPreview file={preview} sessionId={sessionId}
            close={() => setPreview(null)} expired={signOut} />}
          {modal === "upload" && (
            <UploadDialog documents={docs} saving={saving} failure={failure} add={add} close={close} />
          )}
          {modal === "file" && (
            <Dialog title="Document details" close={close}>
              <div className="row filename">
                <Pdf />
                {target.name}
              </div>
              <p>
                {target.error_message || target.status} · {target.chunk_count} passages
              </p>
              <button className="secondary" onClick={() => {
                close();
                setPreview({ id: target.id, name: target.name });
              }}>View PDF</button>
              {target.status === "PROCESSED" && <>
                <button className="secondary" onClick={() => {
                  setScope([target.id]); setPeriod({ mode: "CURRENT" }); setDrawer(false); close();
                }}>Use only this PDF</button>
                <VersionForm doc={target} docs={ready} sessionId={sessionId} handle={handle} />
              </>}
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
                Permanently delete {target.name} from your account? Existing answers and citations
                stay in the conversation. Your original file stays on your device.
              </p>
              <div className="row">
                <button className="secondary" onClick={close}>
                  Cancel
                </button>
                {failure && <p role="alert">{failure}</p>}
                <button disabled={saving} className="primary red" onClick={remove}>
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
                  Files stay in your account. Questions and relevant excerpts go to Groq for answers.
                  Select individual PDFs to read them as written. For current policies,
                  choose All documents and Current. Use As of date to check a past date.
                  Saved answers and excerpts remain until you delete the chat. Each question stands alone. For comparisons, select individual files and choose Compare PDFs.
                </p>
              </div>
            </Dialog>
          )}

          {modal === "manage" && (
            <Dialog title="Manage chat" close={() => !editing && close()}>
              {failure && <p role="alert">{failure}</p>}
              <form onSubmit={(event) => {
                event.preventDefault();
                const title = event.currentTarget.elements.chatTitle.value.trim();
                if (!title) return;
                manageChat(title);
              }}>
                <input className="search" name="chatTitle" aria-label="Chat title"
                  required maxLength={80} defaultValue={titleOf(target).slice(0, 80)} />
                <button type="submit" className="secondary" disabled={editing}>Save name</button>
              </form>
              <button className="secondary danger" disabled={editing} onClick={() => setModal("deleteChat")}>
                <Trash2 /> Delete chat
              </button>
            </Dialog>
          )}
          {modal === "deleteChat" && (
            <Dialog title="Delete chat?" close={() => !editing && close()}>
              {failure && <p role="alert">{failure}</p>}
              <p>Delete “{titleOf(target)}” and its messages? All PDFs will stay in Files.</p>
              <button className="primary red" disabled={editing} onClick={() => manageChat(null)}>Confirm deletion</button>
            </Dialog>
          )}

          {modal === "account" && (
            <Dialog title={user} close={close}>
              <p>Personal workspace · Saved chats</p>
              <button
                className="secondary"
                onClick={() => {
                  signOut();
                }}
              >
                <LogOut />
                Sign out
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
    </div>
  );
}
