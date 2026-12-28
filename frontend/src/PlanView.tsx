import { useEffect, useState, type ReactNode } from "react";
import { api, type Progress } from "./api";
import { due } from "./cards";
import { cardsOf, keepPlan, planOf, progressOf } from "./memory";
import { addDays, ahead, answered, dayOf, daysTo, finished, isDay, needed, newPlan, pagesText, planFor, replan, soFar, titles, toAsk, type Ahead, type Plan, type Topic } from "./plan";
import { useTask } from "./shared";

const LONGEST = 365, SHOWN = 7;
const AT_ONCE = 5;   // more pages than this make a thin explanation
const CHOICES: [string, number][] = [["In 3 days", 3], ["In a week", 7], ["In two weeks", 14], ["In a month", 30]];
const named = (day: string) => new Date(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10)).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "long" });
const capital = (s: string) => s[0].toUpperCase() + s.slice(1);
const some = (topics: Topic[]) => { const t = titles(topics); return t.slice(0, 3).join(", ") + (t.length > 3 ? ` and ${t.length - 3} more` : ""); };
const many = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;

/** The saved plan, moved on to this day. A new day is saved at once: answers count from its first look. */
function todays(doc: string, rows: Progress[], date: string): Plan | null {
  const plan = planOf(doc), now = plan && planFor(plan, rows, date);
  if (now && now !== plan) keepPlan(doc, now);
  return now;
}

/** On the first screen: today's part of the plan, or an invitation to make one. */
export function TodayCard({ doc, onViva, onPlan }: { doc: string; onViva: () => void; onPlan: () => void }) {
  const rows = progressOf(doc), date = dayOf(Date.now()), plan = todays(doc, rows, date);
  const left = plan ? daysTo(date, plan.ready) : 0;
  if (!plan || left < 0) return (
    <div className="face">
      <p><strong>Exam or viva coming up?</strong> Answer three questions from these notes, or get a plan for each day until then.</p>
      <div className="actions"><button className="dark" onClick={onViva}>Face a viva</button><button className="light" onClick={onPlan}>Plan my days</button></div>
    </div>
  );
  const t = plan.today!;
  return (
    <div className="face">
      <p><strong>{left === 0 ? "Today is the day." : `${many(left, "day")} to go.`}</strong> {finished(t, rows) ? "You're done for today."
        : t.pages.length ? `Today: ${pagesText(t.pages)}.` : left === 0 ? "Look at your mistakes once more." : "Every page is covered. Keep it fresh."}</p>
      <button className="dark" onClick={onPlan}>Open today's plan</button>
    </div>
  );
}

export function PlanView({ doc, onExplain, onViva, onGo, onChanged }: {
  doc: string; onExplain: (question: string) => void; onViva: (pages: number[]) => void; onGo: (mode: "quiz" | "paper" | "revise") => void; onChanged: () => void;
}) {
  const rows = progressOf(doc), date = dayOf(Date.now());
  const [plan, setPlan] = useState<Plan | null>(() => todays(doc, rows, date));
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [picking, setPicking] = useState(false);
  const [all, setAll] = useState(false);
  const loading = useTask<"pages">();
  const save = (p: Plan | null) => { setPlan(p); keepPlan(doc, p ?? undefined); onChanged(); };
  const load = () => loading.run("pages", async () => {
    const found = await api.studyPages(doc);
    setTopics(found);
    const now = planOf(doc);   // a scan may have been read since the plan was made
    if (now && found.length && found.map((t) => t.page).join() !== now.topics.map((t) => t.page).join()) save(replan(now, { topics: found }, progressOf(doc), dayOf(Date.now())));
  });
  useEffect(() => { void load(); }, [doc]);  // eslint-disable-line react-hooks/exhaustive-deps

  const left = plan ? daysTo(date, plan.ready) : 0;
  const choose = (ready: string) => { save(plan ? replan(plan, { ready }, rows, date) : newPlan(ready, topics!, rows, date)); setPicking(false); };

  if (!plan || picking || left < 0) {
    const n = (plan?.topics ?? topics)?.length;
    return (
      <div className="panel ready">
        <h1>{plan && left < 0 ? "That day has passed" : "When do you want to be ready?"}</h1>
        <p className="lede">Pick the day of your exam or viva. {n ? `I'll share the ${many(n, "page")} worth studying over the days until then` : "I'll share your pages over the days until then"} and tell you what to do each day.</p>
        {n === 0 ? <p className="error inline">These notes have too little text for a plan.</p>
          : loading.error && !plan ? <><p role="alert" className="error inline">{loading.error}</p><button className="light" onClick={() => void load()}>Try again</button></>
          : <PickDay date={date} disabled={!plan && !topics} onPick={choose} />}
        {plan && <button className="quiet" onClick={() => (left < 0 ? save(null) : setPicking(false))}>{left < 0 ? "Delete this plan" : "Keep my plan as it is"}</button>}
      </div>
    );
  }

  const t = plan.today!, done = finished(t, rows), next = ahead(plan, rows, date);
  const { pages: known, days } = soFar(plan, rows);
  const cards = cardsOf(doc), waiting = due(cards, Date.now()).length;
  const pages = plan.topics.filter((x) => t.pages.includes(x.page));
  const more = known < plan.topics.length;
  return (
    <div className="panel work">
      <div className="column">
        <p className="cite">Ready by {named(plan.ready)}</p>
        <h1>{left === 0 ? "Today is the day" : `${many(left, "day")} to go`}</h1>
        <div className="known">
          <div className="bar" aria-hidden="true"><span style={{ width: `${plan.topics.length ? (known / plan.topics.length) * 100 : 0}%` }} /></div>
          <p className="cite">{known} of {many(plan.topics.length, "page")} covered{days > 0 && `, studied on ${many(days, "day")}`}</p>
        </div>
        <h2>{done ? "Done for today" : "Today"}</h2>
        <ul className="tasks">
          {pages.length > 0 && <>
            <Task done={t.read || done} title={`Go through ${pagesText(t.pages)}`} note={some(pages)}
                  action={<button className="light small" onClick={() => { save({ ...plan, today: { ...t, read: true } }); onExplain(`Explain ${pagesText(t.pages.slice(0, AT_ONCE))} from the basics`); }}>{t.pages.length > AT_ONCE ? `Explain the first ${AT_ONCE}` : `Explain ${pages.length === 1 ? "it" : "them"} to me`}</button>} />
            <Task done={done} title={needed(t) === 1 ? "Answer a viva question on it" : `Answer viva questions on ${needed(t)} of them`} note={`${Math.min(answered(t, rows), needed(t))} of ${needed(t)} done`}
                  action={<button className={done ? "light small" : "dark small"} onClick={() => onViva(toAsk(t, rows))}>{done ? "Ask me more" : "Start the viva"}</button>} />
          </>}
          {pages.length === 0 && left > 1 && <Task done={false} title="Take a quiz" note="Every page is covered. This keeps it fresh." action={<button className="dark small" onClick={() => onGo("quiz")}>Open the quiz</button>} />}
          {left === 1 && <Task done={false} title="Sit a mock paper" note="One timed paper, so that tomorrow feels familiar." action={<button className="light small" onClick={() => onGo("paper")}>Open the mock paper</button>} />}
          <Task done={cards.length > 0 && waiting === 0} title={waiting ? `Revise ${many(waiting, "question")}` : cards.length ? "Nothing left to revise today" : "Revise what you missed"}
                note={cards.length ? "Mistakes come first." : "Questions you get wrong today come back here."}
                action={waiting > 0 && <button className="light small" onClick={() => onGo("revise")}>Revise</button>} />
        </ul>
        {done && more && left > 0 && <button className="light" onClick={() => save(replan(plan, {}, rows, date))}>Give me more pages today</button>}
        {next.length > 0 && <>
          <h2>After that</h2>
          <ol className="days">{(all ? next : next.slice(0, SHOWN)).map((d) => <li key={d.date}><strong>{named(d.date)}</strong><span>{what(d)}</span></li>)}</ol>
          {next.length > SHOWN && !all && <button className="quiet" onClick={() => setAll(true)}>Show all {next.length} days</button>}
        </>}
        <p className="cite">Miss a day and its pages are shared over the days that are left. A page with less than half of the marks comes back.</p>
        <div className="actions">
          <button className="quiet" onClick={() => setPicking(true)}>Change the day</button>
          <button className="quiet" onClick={() => save(null)}>Delete this plan</button>
        </div>
      </div>
    </div>
  );
}

const what = (d: Ahead) => (d.kind === "exam" ? "The day itself" : d.kind === "mock" ? "Mock paper, and your mistakes" : d.kind === "revise" ? "Quiz and revision"
  : `${capital(pagesText(d.topics.map((t) => t.page)))}${some(d.topics) && `: ${some(d.topics)}`}`);

function Task({ done, title, note, action }: { done: boolean; title: string; note: string; action: ReactNode }) {
  return (
    <li className={done ? "done" : undefined}>
      <span className="tick" role="img" aria-label={done ? "Done" : "To do"}>{done && <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3.5 8.5 3 3 6-7" /></svg>}</span>
      <div><strong>{title}</strong>{note && <span className="cite">{note}</span>}</div>
      {action}
    </li>
  );
}

function PickDay({ date, disabled, onPick }: { date: string; disabled: boolean; onPick: (day: string) => void }) {
  const [day, setDay] = useState("");
  const first = addDays(date, 1), last = addDays(date, LONGEST);
  const fits = isDay(day) && day >= first && day <= last;
  return (
    <>
      <div className="starters">{CHOICES.map(([label, n]) => <button key={n} disabled={disabled} onClick={() => onPick(addDays(date, n))}>{label}</button>)}</div>
      <form className="day" onSubmit={(e) => { e.preventDefault(); if (fits && !disabled) onPick(day); }}>
        <label htmlFor="day">Or pick the date</label>
        <input id="day" type="date" min={first} max={last} value={day} onChange={(e) => setDay(e.target.value)} />
        <button type="submit" className="dark" disabled={!fits || disabled}>Make my plan</button>
        {isDay(day) && !fits && <p role="alert" className="error inline">Pick a day between tomorrow and a year from now.</p>}
      </form>
    </>
  );
}
