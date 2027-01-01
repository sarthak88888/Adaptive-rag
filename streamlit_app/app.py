import os
import uuid

import requests
import streamlit as st


def setting(name: str, default: str = "") -> str:
    if name in globals().get("BACKEND", {}):  # set by standalone/app.py
        return globals()["BACKEND"][name]
    try:
        return st.secrets[name]
    except Exception:
        return os.getenv(name, default)


API_URL = setting("API_URL", "http://localhost:8000").rstrip("/")
API_KEY = setting("API_KEY")
WAKING = "(the first request can take about a minute if the server was asleep)"

st.set_page_config(page_title="Adaptive RAG", page_icon="🧠")


def call(method: str, path: str, **kwargs) -> tuple[dict | None, str | None]:
    """Return (data, None) on success or (None, message) on failure."""
    try:
        response = requests.request(
            method, f"{API_URL}{path}", headers={"X-API-Key": API_KEY}, timeout=180, **kwargs
        )
        if response.ok:
            return response.json(), None
        detail = response.json().get("detail")
        return None, detail if isinstance(detail, str) else "That request was not valid."
    except requests.exceptions.RequestException:
        return None, "Could not reach the server. Try again in a minute."
    except ValueError:
        return None, "The server returned an unexpected response. Try again in a minute."


def new_session() -> None:
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.messages = []
    st.session_state.documents = []


def show_details(message: dict) -> None:
    citations = message.get("citations") or []
    if citations:
        with st.expander(f"Sources ({len(citations)})"):
            for c in citations:
                page = f", page {c['page']}" if c.get("page") else ""
                st.markdown(f"**[{c['id']}]**")
                if c.get("url"):
                    st.link_button(c["source"], c["url"])
                else:
                    st.text(f"{c['source']}{page}")
                st.text(c["snippet"])  # plain text: document content is not trusted markup
    if metrics := message.get("metrics"):
        origin = {"index": "Your documents", "search": "Web search", "general": "General knowledge"}
        tokens = metrics["input_tokens"] + metrics["output_tokens"]
        st.caption(
            f"{origin.get(message.get('route'), '')} · {metrics['latency_ms'] / 1000:.1f} s · "
            f"{tokens:,} tokens · {metrics['cost_usd']:.5f} USD"
        )


if "session_id" not in st.session_state:
    new_session()

with st.sidebar:
    st.header("Documents")
    uploaded = st.file_uploader("PDF, TXT or Markdown", type=["pdf", "txt", "md"])
    description = st.text_input("What is it about? (optional)", max_chars=500)
    if uploaded is not None and st.button("Upload", type="primary"):
        with st.spinner(f"Reading and indexing {WAKING}..."):
            data, error = call(
                "POST", "/rag/documents/upload",
                files={"file": (uploaded.name, uploaded.getvalue())},
                data={"session_id": st.session_state.session_id, "description": description},
            )
        if error:
            st.error(error)
        elif data["document"]["already_indexed"]:
            st.info("This file is already in the session.")
        else:
            st.session_state.documents.append(data["document"])
            st.success("Ready. Ask a question about it.")
    for doc in st.session_state.documents:
        st.text(f"{doc['name']} ({doc['chunks']} chunks)")

    st.divider()
    if st.button("Delete my data and start over"):
        _, error = call("DELETE", f"/rag/sessions/{st.session_state.session_id}")
        if error:
            st.error(error)
        else:
            new_session()
            st.rerun()
    st.caption("Uploads and chats are deleted automatically after a few days. "
               "Don't upload anything confidential to this demo.")

st.title("Adaptive RAG")
st.caption("Ask a question. It is answered from your documents, general knowledge or a live web search.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])
        show_details(message)

if prompt := st.chat_input("Ask a question...", max_chars=2000):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant"):
        with st.spinner(f"Thinking {WAKING}..."):
            data, error = call(
                "POST", "/rag/query",
                json={"query": prompt, "session_id": st.session_state.session_id},
            )
        if error:
            st.error(error)
            reply = {"role": "assistant", "content": f"⚠️ {error}"}
        else:
            reply = {
                "role": "assistant", "content": data["result"]["content"],
                "citations": data["citations"], "route": data["route"], "metrics": data["metrics"],
            }
            st.write(reply["content"])
            show_details(reply)
    st.session_state.messages.append(reply)
