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

function RowsTable({ rows }) {
  if (!rows) return null;
  if (rows.length === 0) return <p className="muted">The query returned no rows.</p>;

  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => <td key={c}>{row[c] === null || row[c] === undefined ? "" : String(row[c])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Message({ message }) {
  return (
    <div className={`message ${message.role}${message.error ? " error" : ""}`}>
      <div className="text">{message.text}</div>
      {message.sql && (
        <details>
          <summary>SQL</summary>
          <pre>{message.sql}</pre>
        </details>
      )}
      <RowsTable rows={message.rows} />
      {message.file && (
        // The API sends the file as an attachment, so the browser downloads it
        <a className="download" href={`${API_URL}/files?path=${encodeURIComponent(message.file)}`}>
          Download {message.file.split("/").pop()}
        </a>
      )}
    </div>
  );
}

export default function App() {
  const [threadId, setThreadId] = useState(sessionThreadId);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottom = useRef(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function send(event) {
    event.preventDefault();
    const question = input.trim();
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
      setMessages((m) => [...m, { role: "assistant", error: true, text: `Sorry, something went wrong: ${e.message}` }]);
    } finally {
      setLoading(false);
    }
  }

  function newConversation() {
    const id = crypto.randomUUID();
    sessionStorage.setItem("thread_id", id);
    setThreadId(id);
    setMessages([]);
  }

  return (
    <div className="app">
      <header>
        <h1>AI Data Agent</h1>
        <button type="button" onClick={newConversation} disabled={loading}>New conversation</button>
      </header>

      <main className="messages">
        {messages.length === 0 && (
          <p className="muted">Ask about the ride-sharing database, e.g. "How many rides were cancelled?"</p>
        )}
        {messages.map((m, i) => <Message key={i} message={m} />)}
        {loading && <div className="message assistant loading">Thinking…</div>}
        <div ref={bottom} />
      </main>

      <form className="composer" onSubmit={send}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question…"
          disabled={loading}
          autoFocus
        />
        <button type="submit" disabled={loading || !input.trim()}>Send</button>
      </form>
    </div>
  );
}
