import { useEffect, useRef, useState } from "react";

// Set: that URL. Empty or unset in a build: the same origin (FastAPI serves the app). Dev server: local API.
const API_URL = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://localhost:8000" : "");

// Sent with every request when the server has an ACCESS_CODE; kept for this tab only
const accessHeaders = () => {
  const code = sessionStorage.getItem("access_code");
  return code ? { "X-Access-Code": code } : {};
};

// A plain link can't send the access code header, so fetch the file and save it from memory
async function downloadFile(event, url, name) {
  event.preventDefault();
  try {
    const response = await fetch(url, { headers: accessHeaders() });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blobUrl = URL.createObjectURL(await response.blob());
    const a = Object.assign(document.createElement("a"), { href: blobUrl, download: name });
    a.click();
    URL.revokeObjectURL(blobUrl);
  } catch (e) {
    alert(`Download failed: ${e.message}`);
  }
}

// One conversation per browser tab: sessionStorage survives a reload but not a new tab
function sessionThreadId() {
  let id = sessionStorage.getItem("thread_id");
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem("thread_id", id);
  }
  return id;
}

// The agent answers in a little markdown: **bold**, `code` and "-", "*" or "1." lists.
// Turned into React elements (never raw HTML), so nothing in an answer can inject markup.
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>;
    return part;
  });
}

function AnswerText({ text }) {
  const blocks = [];
  for (const line of text.split("\n")) {
    const item = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
    const last = blocks[blocks.length - 1];
    if (item) {
      const ordered = Boolean(item[1]);
      if (last?.type === "list" && last.ordered === ordered) last.items.push(item[2]);
      else blocks.push({ type: "list", ordered, items: [item[2]] });
    } else if (line.trim() === "") {
      blocks.push({ type: "gap" });
    } else if (last?.type === "para") {
      last.lines.push(line);
    } else {
      blocks.push({ type: "para", lines: [line] });
    }
  }
  return (
    <div className="answer-text">
      {blocks.map((b, i) => {
        if (b.type === "list") {
          const List = b.ordered ? "ol" : "ul";
          return <List key={i}>{b.items.map((it, j) => <li key={j}>{inline(it)}</li>)}</List>;
        }
        if (b.type === "para") return <p key={i}>{b.lines.map((l, j) => <span key={j}>{j > 0 && <br />}{inline(l)}</span>)}</p>;
        return null;
      })}
    </div>
  );
}

const isNumber = (v) => typeof v === "number" || (typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v));

function RowsTable({ rows }) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  const numeric = new Set(columns.filter((c) => rows.every((r) => r[c] == null || isNumber(r[c]))));
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{columns.map((c) => <th key={c} className={numeric.has(c) ? "num" : ""}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c} className={numeric.has(c) ? "num" : ""}>{row[c] == null ? "" : String(row[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Result({ message }) {
  const [open, setOpen] = useState(null); // "data", "sql" or null
  const { rows, sql, file } = message;
  const hasRows = Array.isArray(rows) && rows.length > 0;
  if (!sql && !hasRows && !file) return null;

  const toggle = (name) => setOpen((o) => (o === name ? null : name));
  return (
    <div className="result">
      <div className="result-bar">
        {hasRows && (
          <button type="button" className="link" onClick={() => toggle("data")} aria-expanded={open === "data"}>
            {rows.length === 1 ? "1 row" : `${rows.length.toLocaleString()} rows`}
          </button>
        )}
        {sql && (
          <button type="button" className="link" onClick={() => toggle("sql")} aria-expanded={open === "sql"}>
            SQL
          </button>
        )}
        {file && (
          // The API sends the file as an attachment, so the browser downloads it
          <a
            className="link"
            href={`${API_URL}/files?path=${encodeURIComponent(file)}`}
            onClick={(e) => downloadFile(e, `${API_URL}/files?path=${encodeURIComponent(file)}`, file.split("/").pop())}
          >
            Download {file.split("/").pop()}
          </a>
        )}
      </div>
      {open === "data" && <RowsTable rows={rows} />}
      {open === "sql" && <pre className="sql">{sql}</pre>}
    </div>
  );
}

function Exchange({ question, reply }) {
  return (
    <section className="exchange">
      <h2 className="question">{question.text}</h2>
      {reply && (
        <div className={`answer${reply.error ? " error" : ""}`}>
          <AnswerText text={reply.text} />
          {!reply.error && <Result message={reply} />}
        </div>
      )}
    </section>
  );
}

// After 5 seconds the server is probably starting up (a free host sleeps when idle)
function Working() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 5000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="working" role="status">
      {slow ? "Waking up the server, this can take up to a minute." : "Loading…"}
    </p>
  );
}

function AccessCodeForm({ onSubmit, error }) {
  const [code, setCode] = useState("");
  function submit(event) {
    event.preventDefault();
    if (code.trim()) onSubmit(code.trim());
  }
  return (
    <>
      {error && <p className="note error">{error}</p>}
      <form className="composer" onSubmit={submit}>
        <input
          type="password"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          placeholder="Access code"
          autoFocus
        />
        <button type="submit" className="send" disabled={!code.trim()}>Enter</button>
      </form>
    </>
  );
}

// Pairs each question with the reply that follows it
function exchanges(messages) {
  const list = [];
  for (const m of messages) {
    if (m.role === "user") list.push({ question: m, reply: null });
    else if (list.length) list[list.length - 1].reply = m;
  }
  return list;
}

export default function App() {
  const [threadId, setThreadId] = useState(sessionThreadId);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [etlEnabled, setEtlEnabled] = useState(true);
  const [needsCode, setNeedsCode] = useState(false);
  const [codeError, setCodeError] = useState("");
  const bottom = useRef(null);
  const inputRef = useRef(null);

  // What this server allows; also starts waking it up before the first question
  useEffect(() => {
    fetch(`${API_URL}/health`)
      .then((r) => r.json())
      .then((h) => {
        setEtlEnabled(h.etl_enabled !== false);
        setNeedsCode(Boolean(h.access_code_required) && !sessionStorage.getItem("access_code"));
      })
      .catch(() => {}); // the first question will show the error
  }, []);

  function saveCode(code) {
    sessionStorage.setItem("access_code", code);
    setCodeError("");
    setNeedsCode(false);
  }

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function ask(text) {
    const question = text.trim();
    if (!question || loading) return;

    setInput("");
    setMessages((m) => [...m, { role: "user", text: question }]);
    setLoading(true);
    try {
      const response = await fetch(`${API_URL}/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...accessHeaders() },
        body: JSON.stringify({ question, thread_id: threadId }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        // Ask for the code again, and drop the question it rejected so it can be asked again
        sessionStorage.removeItem("access_code");
        setCodeError("That access code didn't work.");
        setNeedsCode(true);
        setInput(question);
        setMessages((m) => m.slice(0, -1));
        return;
      }
      if (!response.ok) {
        // The server's message is already written for the user; otherwise show the status
        const error = new Error(typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`);
        error.fromServer = typeof data.detail === "string";
        throw error;
      }
      setMessages((m) => [...m, { role: "assistant", text: data.answer || "(no answer)", sql: data.sql, rows: data.rows, file: data.file }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", error: true, text: e.fromServer ? e.message : `Something went wrong: ${e.message}` }]);
    } finally {
      setLoading(false);
      inputRef.current?.focus();
    }
  }

  function send(event) {
    event.preventDefault();
    ask(input);
  }

  function newConversation() {
    const id = crypto.randomUUID();
    sessionStorage.setItem("thread_id", id);
    setThreadId(id);
    setMessages([]);
    inputRef.current?.focus();
  }

  return (
    <div className="app">
      <header>
        <div className="brand">
          <h1>AskData</h1>
          <span className="tagline">Your data, in plain English</span>
        </div>
        {messages.length > 0 && (
          <button type="button" className="link quiet" onClick={newConversation} disabled={loading}>New</button>
        )}
      </header>
      {!etlEnabled && <p className="note">SQL questions only. ETL runs locally in a sandbox.</p>}

      <main className="log">
        {exchanges(messages).map((x, i) => <Exchange key={i} {...x} />)}
        {loading && <Working />}
        <div ref={bottom} />
      </main>

      {needsCode ? <AccessCodeForm onSubmit={saveCode} error={codeError} /> : (
      <form className="composer" onSubmit={send}>
        <input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about rides, payments, ratings…"
          disabled={loading}
          autoFocus
        />
        <button type="submit" className="send" disabled={loading || !input.trim()} >Ask</button>
      </form>
      )}
    </div>
  );
}
