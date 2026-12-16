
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
import { checkFile } from "../lib/demo";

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

export function Upload({ documents, add, close }) {
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const input = useRef(null);
  async function pick(files) {
    if (!files.length) return;
    if (files.length > 1) return setError("Select one PDF at a time.");
    const file = files[0];
    if (
      documents.some(
        (doc) => doc.name.toLowerCase() === file.name.toLowerCase(),
      )
    )
      return setError("A file with this name is already in your list.");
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
        <strong>Drop a PDF here or browse</strong>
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
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <p>
        Demo mode checks the file locally and simulates processing. Only sample
        documents have answers. Reloading clears your uploads.
      </p>
    </Dialog>
  );
}

// The demo never reads, sends or stores the password field.
export function AccountScreen({ onEnter, theme }) {
  const [register, setRegister] = useState(false);
  const [show, setShow] = useState(false);
  return (
    <main className="auth">
      {theme}
      <form
        key={String(register)}
        onSubmit={(e) => {
          e.preventDefault();
          onEnter(
            register
              ? e.currentTarget.elements.fullname.value.trim() || "Guest"
              : "Vaidehi Magare",
          );
        }}
        autoComplete="off"
      >
        <div className="brand row">
          <Logo />
          ClarityAI
        </div>
        <h1>{register ? "Create an account" : "Welcome back"}</h1>
        <p>
          Demo only. Use fictional details. No account or password will be
          saved.
        </p>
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
          <input type="email" placeholder="name@example.com" required />
        </label>
        <label>
          Demo password
          <div className="pass">
            <input
              type={show ? "text" : "password"}
              autoComplete="new-password"
              placeholder="At least 8 characters"
              required
              minLength={8}
            />
            <IconButton
              label={show ? "Hide password" : "Show password"}
              onClick={() => setShow(!show)}
            >
              {show ? <EyeOff /> : <Eye />}
            </IconButton>
          </div>
        </label>
        <button className="primary">
          {register ? "Create demo account" : "Sign in"}
          <ArrowRight />
        </button>
        <button
          type="button"
          className="secondary"
          onClick={() => onEnter("Vaidehi Magare")}
        >
          Continue with sample documents
        </button>
        <button
          type="button"
          className="link"
          onClick={() => {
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
