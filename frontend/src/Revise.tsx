import { useEffect, useState } from "react";
import { due, mistakes, review, when, type Card } from "./cards";
import { cardsOf, keepCards } from "./memory";
import { printSheet, Sheet } from "./print";
import { PageView } from "./shared";
import { Words } from "./Words";

/** Questions the student has answered before, wrong ones first. It works from this browser and calls no model. */
export function Revise({ doc, name, onBusy }: { doc: string; name: string; onBusy: (on: boolean) => void }) {
  const [cards, setCards] = useState<Card[]>(() => cardsOf(doc));
  const [queue, setQueue] = useState<string[]>([]);
  const [again, setAgain] = useState<string[]>([]);   // got wrong in this round, asked once more at its end
  const [at, setAt] = useState(0);
  const [choice, setChoice] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [right, setRight] = useState(0);
  const now = Date.now();
  const ready = due(cards, now), wrong = mistakes(cards);
  const card = cards.find((c) => c.id === queue[at]);

  const going = !!card;
  useEffect(() => { onBusy(going); return () => onBusy(false); }, [going]);  // eslint-disable-line react-hooks/exhaustive-deps

  function begin(set: Card[]) { setQueue(set.map((c) => c.id)); setAgain([]); setAt(0); setRight(0); setChoice(null); setOpen(false); }
  function mark(ok: boolean) {
    // Read again: another tab may have added cards.
    const next = cardsOf(doc).map((c) => (c.id === card!.id ? review(c, ok, Date.now()) : c));
    setCards(next); keepCards(doc, next);
    const repeat = again.includes(card!.id);
    if (ok && !repeat) setRight(right + 1);
    if (!ok && !repeat) { setAgain([...again, card!.id]); setQueue([...queue, card!.id]); }
  }
  const forward = () => { setAt(at + 1); setChoice(null); setOpen(false); };

  if (!card) {
    const done = queue.length > 0;
    const soonest = Math.min(...cards.map((c) => c.due));
    return (
      <div className="panel ready">
        <h1>{done ? `You knew ${right} of ${queue.length - again.length}` : !cards.length ? "Nothing to revise yet" : ready.length ? `${ready.length} to revise today` : "You're done for today"}</h1>
        <p className="lede">{!cards.length ? "Every question you answer in a viva, quiz or mock paper is saved here. The ones you miss come back first."
          : ready.length ? "Mistakes come first. Each time you get one right, it comes back later." : `The next one comes back ${when(soonest, now)}.`}</p>
        {cards.length > 0 && (
          <div className="actions">
            {ready.length > 0 ? <button className="dark" onClick={() => begin(ready)}>Start revising</button>
              : <button className="light" onClick={() => begin(cards)}>Practise anyway</button>}
            {wrong.length > 0 && <button className="light" onClick={() => printSheet("mistakes")}>Print my mistakes</button>}
          </div>
        )}
        {wrong.length > 0 && <Booklet name={name} cards={wrong} />}
      </div>
    );
  }
  const spoken = !card.options.length;
  const look = (i: number) => (choice === null ? "" : i === card.answer ? "right" : i === choice ? "wrong" : "");
  return (
    <>
      <div className={open ? "panel work open" : "panel work"}>
        <div className="column ask" key={at}>
          <p className="cite">{at + 1} of {queue.length}: {card.topic}</p>
          <h1 className="question" lang={card.language}><Words of={card.question} /></h1>
          {!spoken && (
            <ol className="options" lang={card.language}>
              {card.options.map((o, i) => (
                <li key={o}><button className={look(i)} disabled={open} onClick={() => { setChoice(i); setOpen(true); mark(i === card.answer); }}>
                  <span className="num" lang="en">{"ABCD"[i]}</span>
                  <span><Words of={o} />{look(i) && <span className="mark-word" lang="en">{look(i) === "right" ? "Correct answer" : "Your answer"}</span>}</span>
                </button></li>
              ))}
            </ol>
          )}
          {!spoken && open && <div className="result" role="status"><h2>{choice === card.answer ? "Correct" : "Not quite"}</h2><p lang={card.language}><Words of={card.explanation} /></p></div>}
          {spoken && !open && <><p>Say your answer aloud, then check it.</p><button className="dark" onClick={() => setOpen(true)}>Show the answer</button></>}
          {spoken && open && (
            <div className="points" role="status">
              <h2>A complete answer says</h2>
              <ul lang={card.language}>{card.points.map((p, i) => <li key={i}>{p}</li>)}</ul>
            </div>
          )}
        </div>
        {open && <PageView doc={doc} shown={card} />}
      </div>
      <div className="next">
        {open && !spoken && <button className="dark" onClick={forward}>{at + 1 < queue.length ? "Next" : "Finish"}</button>}
        {open && spoken && <><button className="dark" onClick={() => { mark(true); forward(); }}>I knew it</button><button className="light" onClick={() => { mark(false); forward(); }}>Not yet</button></>}
        <button className="quiet" onClick={() => { setQueue([]); setAt(0); }}>Stop</button>
      </div>
    </>
  );
}

/** Only on paper: the questions first, then the answers, so the sheet can be used as a test. */
function Booklet({ name, cards }: { name: string; cards: Card[] }) {
  return (
    <Sheet kind="mistakes">
      <h1>My mistakes</h1>
      <p>{name}</p>
      <ol>
        {cards.map((c) => (
          <li key={c.id} lang={c.language}><Words of={c.question} />
            {c.options.length > 0 && <ul>{c.options.map((o, i) => <li key={o}>{"ABCD"[i]}. <Words of={o} /></li>)}</ul>}
          </li>
        ))}
      </ol>
      <h2 className="answers">Answers</h2>
      <ol>
        {cards.map((c) => (
          <li key={c.id} lang={c.language}>{c.options.length ? `${"ABCD"[c.answer]}. ${c.options[c.answer]}. ${c.explanation}` : c.points.join(" ")} <span lang="en">(page {c.page})</span></li>
        ))}
      </ol>
    </Sheet>
  );
}
