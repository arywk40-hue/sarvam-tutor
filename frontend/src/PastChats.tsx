import { useState } from "react";
import { dayOf, titleOf, type Chat } from "./chats";

/** Chats from this browser, newest first. */
export function Chats({ chats, open, onOpen, onRemove }: { chats: Chat[]; open?: string; onOpen: (c: Chat) => void; onRemove: (c: Chat) => void }) {
  const [sure, setSure] = useState("");   // the chat whose Delete was pressed once
  return (
    <ul className="chats">
      {chats.map((c) => (
        <li key={c.id}>
          <button className="past" aria-current={c.id === open ? "true" : undefined} onClick={() => onOpen(c)}>
            <span lang="und">{titleOf(c)}</span>
            <small>{dayOf(c.updated)} · {c.notes}</small>
          </button>
          <button className="quiet" aria-label={`Delete the chat ${titleOf(c)}`} onBlur={() => setSure("")}
                  onClick={() => { if (sure === c.id) { setSure(""); onRemove(c); } else setSure(c.id); }}>{sure === c.id ? "Sure?" : "Delete"}</button>
        </li>
      ))}
    </ul>
  );
}
