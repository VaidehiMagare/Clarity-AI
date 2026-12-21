
// THEME, UPLOADS & AUTHENTICATION

import { useState, useEffect, useRef } from "react";
import {
  Sun,
  Moon,
  X,
  UploadCloud,
  ArrowRight,
  Eye,
  EyeOff,
} from "lucide-react";
import { Logo } from "./Artwork";
import { checkFile, request, signIn } from "../lib/api";

export function IconButton({ label, children, ...rest }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="icon"
      {...rest}
    >
      {children}
    </button>
  );
}

export function Theme({ dark, setDark }) {
  return (
    <div className="theme" role="group" aria-label="Color theme">
      {[false, true].map((value) => (
        <IconButton
          label={value ? "Dark theme" : "Light theme"}
          key={String(value)}
          aria-pressed={value === dark}
          onClick={() => {
            setDark(value);
            try {
              localStorage.setItem("clarity-theme", value ? "dark" : "light");
            } catch {}
          }}
        >
          {value ? <Moon /> : <Sun />}
        </IconButton>
      ))}
    </div>
  );
}

export function Dialog({ title, close, children }) {
  const el = useRef(null);
  useEffect(() => {
    const modal = el.current;
    modal.showModal();
    return () => modal.close();
  }, []);
  return (
    <dialog
      ref={el}
      aria-labelledby="modalTitle"
      onCancel={close}
      onClick={(event) => {
        if (event.target === el.current) close();
      }}
    >
      <div className="modal">
        <div className="row between">
          <h2 id="modalTitle">{title}</h2>
          <IconButton label="Close" onClick={close}>
            <X />
          </IconButton>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Upload({ saving, failure, add, close }) {
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const input = useRef(null);
  async function pick(files) {
    if (saving || !files.length) return;
    if (files.length > 1) return setError("Select one PDF at a time.");
    const file = files[0];
    // The workspace assigns a unique ID even when a filename repeats.
    try {
      const problem = await checkFile(file);
      if (problem) return setError(problem);
      add(file);
    } catch {
      setError("Couldn’t open this file. Choose a different PDF.");
    }
  }
  return (
    <Dialog title="Upload a PDF" close={close}>
      <button
        disabled={saving}
        className={"drop " + (over ? "over" : "")}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          pick(e.dataTransfer.files);
        }}
        onClick={() => input.current.click()}
      >
        <UploadCloud size={33} />
        <strong>{saving ? "Uploading…" : "Drop a PDF here or browse"}</strong>
        <small>One PDF up to 10 MB</small>
      </button>
      <input
        type="file"
        accept="application/pdf,.pdf"
        hidden
        ref={input}
        onChange={(e) => {
          pick(Array.from(e.target.files));
          e.target.value = "";
        }}
      />
      {(error || failure) && (
        <p className="error" role="alert">
          {error || failure}
        </p>
      )}
      <p>
        Your PDF is stored in your account. Processing continues after upload.
      </p>
    </Dialog>
  );
}

export function AccountScreen({ onEnter, theme, notice }) {
  const [register, setRegister] = useState(false);
  const [show, setShow] = useState(false);
  const [message, setMessage] = useState(notice);
  const [pending, setPending] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (pending) return;
    const data = new FormData(e.currentTarget);
    const email = data.get("email").trim();
    const password = data.get("password");
    setPending(true);
    setMessage("");
    let created = false;
    try {
      if (register) {
        await request("/auth/register", null, {
          body: { full_name: data.get("fullname").trim(), email, password },
        });
        created = true;
      }
      onEnter(await signIn(email, password));
    } catch (error) {
      if (created) setRegister(false);
      setMessage(created ? "Account created. Please sign in." : error.message);
    } finally {
      setPending(false);
    }
  }
  return (
    <main className="auth">
      {theme}
      <form
        key={String(register)}
        onSubmit={submit}
      >
        <div className="brand row">
          <Logo />
          ClarityAI
        </div>
        <h1>{register ? "Create an account" : "Welcome back"}</h1>
        <p>{register ? "Create your personal PDF library." : "Sign in to ask questions about your PDFs."}</p>
        {message && <p role="alert" className="error">{message}</p>}
        {register && (
          <label>
            Full name
            <input
              name="fullname"
              placeholder="Your name"
              maxLength={40}
              required
            />
          </label>
        )}
        <label>
          Email address
          <input name="email" autoComplete="username" type="email" placeholder="name@example.com" required />
        </label>
        <label>
          Password
          <div className="pass">
            <input
              type={show ? "text" : "password"}
              name="password" autoComplete={register ? "new-password" : "current-password"}
              placeholder={register ? "At least 15 characters" : "Your password"}
              required
              minLength={register ? 15 : 1} maxLength={128}
            />
            <IconButton
              label={show ? "Hide password" : "Show password"}
              onClick={() => setShow(!show)}
            >
              {show ? <EyeOff /> : <Eye />}
            </IconButton>
          </div>
        </label>
        <button className="primary" disabled={pending}>
          {pending ? "Please wait…" : register ? "Create account" : "Sign in"}
          <ArrowRight />
        </button>
        <button
          type="button"
          disabled={pending}
          className="link"
          onClick={() => {
            setMessage("");
            setRegister(!register);
            setShow(false);
          }}
        >
          {register
            ? "Already have an account? Sign in"
            : "New here? Create an account"}
        </button>
      </form>
    </main>
  );
}
