import { useEffect, useRef, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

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
          <a className="link" href={`${API_URL}/files?path=${encodeURIComponent(file)}`}>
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

function Working() {
  return <p className="working" role="status">Loading…</p>;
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
  const bottom = useRef(null);
  const inputRef = useRef(null);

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
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, thread_id: threadId }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`;
        throw new Error(detail);
      }
      setMessages((m) => [...m, { role: "assistant", text: data.answer || "(no answer)", sql: data.sql, rows: data.rows, file: data.file }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", error: true, text: `Something went wrong: ${e.message}` }]);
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
        <h1>Data Agent</h1>
        {messages.length > 0 && (
          <button type="button" className="link quiet" onClick={newConversation} disabled={loading}>New</button>
        )}
      </header>

      <main className="log">
        {exchanges(messages).map((x, i) => <Exchange key={i} {...x} />)}
        {loading && <Working />}
        <div ref={bottom} />
      </main>

      <form className="composer" onSubmit={send}>
        <input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question"
          disabled={loading}
          autoFocus
        />
        <button type="submit" className="send" disabled={loading || !input.trim()} >Ask</button>
      </form>
    </div>
  );
}
