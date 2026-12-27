# Sarvam Tutor

**An examiner for your own notes.** It asks you a question out loud. You answer out loud, in Hindi, English or a mix. Then your own page
is marked: green for what you said, red for what you left out.

![A Hinglish answer about linear regression, beside page 2 of the notes. In one paragraph, the sentence that was said is green and the one that was left out is red.](docs/viva.jpg)

- **Live link:** <https://sarvam-tutor.onrender.com> (after an update or a restart, the first visit can take about a minute)
- **Demo video:** [the whole app in under four minutes](https://drive.google.com/file/d/1UbDVt6hm3DKe7vY6v3PB2IzQs29a9ln4/view)

### Try it in a minute

1. Open the [live link](https://sarvam-tutor.onrender.com) and press **Try sample notes**. No login and no PDF needed.
2. Press **Start the viva**. Answer aloud, or press **Type instead**. Leave something out on purpose.
3. Look at the page beside your answer, then press **Ask me a follow-up**: it goes after the part you missed.
4. After three questions, press **See my result** for every point you left out and the page to practise.

## The problem

You can read your notes ten times and still freeze when an examiner asks one question. Reading feels like knowing. A viva asks for
something else: saying it, in full, in your own words. Most students never practise that, because it needs another person who knows the notes
and has the time. Many also think in one language and are examined in another.

## What is different

- **You do the explaining.** A chatbot explains to you. Here you talk, and it listens for what is missing.
- **The AI does not give the marks.** Sarvam 105B writes the question. A second model, Sarvam Prism, decides for each point whether you
  said it. Our code counts the marks, so the same marking always gives the same score.
- **It shows the proof on your page.** Each point belongs to one sentence of your notes, and that sentence is what gets marked. The quote is copied
  from the PDF by code, never written by a model.
- **It admits doubt.** If Prism has no clear favourite, the point is shown as "Couldn't judge" and is left out of the score.
- **It takes the answer the way students talk.** "One feature ke saath ye ek straight line hai" counts as much as the textbook sentence.

On 40 written answers with known marks, 94 of 96 points were marked as they should be and 2 were left out of the score. On 60 answers in mixed Hindi and English it was 126 of 132, and 6 were left out. How we tested it, and what the
test does not show, is under [Results](#results).

## Before and after the viva

The same notes, a PDF or a link to a website, research paper or public GitHub repo, also work for:

| | |
| --- | --- |
| **Ask a doubt** | Typed, spoken or from a photo: "page 2 samjhao", "simpler please", "what is my professor trying to teach?" The answer links to the page, and background that the notes leave out is marked "Not in your notes" |
| **Study plan** | Pick the day of the exam, and the pages are shared over the days until then. Pages you did badly on come back |
| **Mock paper** | A timed exam written from the notes, with your own marking scheme if you like. It survives a lost connection and a server restart |
| **Quiz and Revise** | Multiple-choice questions that a second model has solved too. Your mistakes come back until you know them |
| **Video lesson** | One topic in about a minute, spoken over the page it comes from |
| **Call the tutor** | Talk about the notes for up to three minutes, and interrupt when you like |
| **Class recordings** | Hear 30 seconds of a lecture in your own language, with subtitles |
| **Revision notes** | The main points on one page, each checked against its source |
| **For AI agents** | The same viva over MCP, tried from Sarvam Cowork. See [Use it from an agent](#use-it-from-an-agent) |

Doubts, lessons, viva, quiz and mock paper all work in English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil and Telugu.

| Ask any doubt, and see the page | Call the tutor, and switch languages |
| --- | --- |
| ![An answer with a formula, beside the page it comes from](docs/doubt.jpg) | ![A call with the tutor in English and Hindi](docs/call.jpg) |

The pictures show the real app. In the call, the student is a computer voice.

Built for the Sarvam Year-End Hackathon 2026, track **Learn a New Skill**. This is an independent project that uses
Sarvam's APIs. It is not an official Sarvam product.

## Status

| Part | State |
| --- | --- |
| Typed PDFs, doubts, viva, quiz, translation, speech, progress, study plan | Working against the live Sarvam API |
| Mock paper | Working against the live Sarvam API; the spoken answers and time-up were tested with fake replies |
| Revision notes | Working against the live Sarvam API, tried on six pages in English and Hindi |
| Video lesson | Working against the live Sarvam API, tried on one Hindi lesson |
| Class recordings | Working against the live Sarvam API, tried on one ten-second English clip into Hindi. It was ready in 90 seconds |
| Spoken doubts | Working against the live Sarvam API with synthetic speech: "the learning rate, no sorry, the closed form solution" came out as the question that was meant |
| Calls with the tutor | Working on the live site and against the live Sarvam API with synthetic speech, in English and Hindi, for about a minute each. Three of the first five test calls dropped, most likely because of weak Wi-Fi, so the app now calls back once and carries on. The calling back was tested with a pretend agent. Not yet tried with a real voice |
| Question from a photo | Working against the live Sarvam API, tried on one printed question. Diagrams are not read |
| Links | Working. Tried on Wikipedia (English, Hindi, Tamil), arXiv, a DOI link, a Nature paper and six public GitHub links |
| Viva in 11 languages | Working against the live Sarvam API. Marking was tried with synthetic speech, once or twice per language |
| Scanned PDFs | Working against the live Sarvam API, tried on a clean two-page scan and one handwritten page with formulas |
| Recording | Checked in Chromium with synthetic speech, also an answer of 50 seconds, which was cut into two pieces and lost no words at the cut. Not yet checked with a real voice or in Safari |
| Hosting | Live on Render from the `Dockerfile`. Opening a PDF, a Hindi doubt, speech and a spoken viva were checked on the live site |
| Connector for AI agents | Working with a standard MCP client: opening notes, a Hinglish doubt, a viva question, marking and weak topics ran against the live Sarvam API. Also tried from Sarvam Cowork on the live site: its agent opened the sample notes, asked one viva question and marked a typed answer. Revision notes through the connector were only tested with fake replies |
| Viva marking | Checked on 100 typed answers with known marks, 60 of them in mixed Hindi and English, see [Results](#results) |

## Set up

You need Python 3.12 or later, Node.js 22 or later and a [Sarvam API key](https://indus.sarvam.ai/key-management).

```bash
cp .env.example .env        # then put your key in SARVAM_API_KEY
```

Backend, in one terminal:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>.

To check your key with two real questions, which spends a little credit:

```bash
(cd backend && .venv/bin/python scripts/first_call.py)
```

### Tests

The tests use fake providers, so they need no key and spend no credits.

```bash
(cd backend && .venv/bin/python -m pytest)
(cd frontend && npm test && npm run build)
```

`eval/claude_test.py` is a second kind of test. Claude Opus, through the Claude Code command line, stands in for Sarvam,
plays a student and checks what the app shows against the notes. It finds mistakes in our prompts, checks and marking. It
does not measure Sarvam's models or real voice. It needs a signed-in Claude Code and uses that plan's limits.

```bash
(cd backend && .venv/bin/python ../eval/claude_test.py ../eval/intro_ml.pdf)
```

### Put it online

On [Render](https://render.com), choose New > Blueprint, pick this repo and paste your Sarvam key when asked. `render.yaml` holds
the rest. The free plan sleeps after 15 idle minutes and then forgets uploaded notes, so the app visits its own address every minute to
stay awake. That uses up to 744 of the 750 free hours that Render gives a workspace each month: run only this one free service there.
An update or a restart still clears the server. The browser then puts the notes and the work on them back.

On any other host: `Dockerfile` builds one container with the site and the API. Give the host `SARVAM_API_KEY` as a secret, use `https` (the
microphone needs it) and run exactly one copy, because notes live in memory. The container limits each visitor to 60 paid
requests a minute and everyone together to 1,500 a day. Change that with `REQUESTS_PER_MINUTE` and `REQUESTS_PER_DAY`.
Dubbing costs ₹40 a minute, so the server cuts each recording itself and allows five clips a day (`CLIPS_PER_DAY`).
Calls cost ₹3.50 a minute. They end after three minutes, and there are ten a day (`CALLS_PER_DAY`).

### Use it from an agent

The server is also an MCP server. In your agent's settings, add a custom MCP server with this address and no sign-in. In Sarvam Cowork that is
**Connectors > Add Custom MCP**, with **No sign-in** as the authentication:

```text
https://sarvam-tutor.onrender.com/mcp
```

Then ask, for example: "Open the notes in this link and take my viva in Hindi, one question at a time." The agent has six tools: `open_notes`,
`ask_notes`, `ask_viva_question`, `mark_viva_answer`, `write_revision_notes` and `show_weak_topics`. The expected points of a viva
question stay on the server until the student has answered, so the agent can't give them away. Scanned PDFs have to be added on the website.

Cowork may say "Couldn't save the MCP server" after half a minute although it did save it. Look under **Connectors > Custom** before adding it
again, and start a new chat so that the tools load.

## Architecture

[DESIGN.md](DESIGN.md) has the high-level and low-level design with diagrams.

```text
React + Vite ── /api ──> FastAPI
                            ├── PyMuPDF ............... typed pages: text blocks with positions
                            ├── link reader ........... websites, papers and GitHub repos, only public addresses
                            ├── Document AI ........... scanned pages: text blocks with positions
                            │        └─> numbered passages, each tied to its page and place
                            ├── our search ............ keywords + meaning, merged; finds the right parts of long notes
                            │        └─ EmbeddingGemma 2 on Sarvam ... vectors for search by meaning
                            ├── Sarvam 105B ........... understands the doubt; writes questions, answers and quizzes
                            ├── our checks ............ schema, passage numbers, repeats; up to 3 tries
                            ├── Sarvam Prism .......... does the passage support this? is this fact right? marks the viva
                            ├── Saaras ................ exact words of an answer
                            ├── Dictate ............... spoken doubts as clean questions
                            ├── Voice Agents .......... address for one call; the browser then talks with the agent
                            ├── Content Studio ........ class recordings in another language
                            ├── Bulbul ................ text to speech
                            └── Mayura ................ translates checked answers
```

- `backend/app/sarvam.py` is the only file that calls Sarvam. The API key stays on the backend.
- `backend/app/llm.py` holds the shared write, check and retry loop. `viva.py`, `tutor.py` and `quiz.py` use it, and
  `paper.py` builds a timed paper from the viva and quiz writers. `summary.py` writes the revision notes. `lesson.py` writes and checks the
  scenes of a video lesson, and the browser draws them (`stage.ts`, `Player.tsx`).
- The model cites a passage number, never a quote, so the quote shown is always the page's own text.
- `backend/app/github.py` joins a public repo's README and up to 10 of its PDFs into one set of notes. It never reads code. A link
  to a folder, a PDF or a `.md` file uses only that.
- `backend/app/web.py` turns a link into notes. A paper's page leads to its PDF; an article becomes clean pages with the site's
  own text. Every address and redirect is checked, so a link can't reach private machines.
- Languages other than English and Hindi are written and checked in English. Only the checked text is translated, in one
  request per question.
- `backend/app/understand.py` reads each doubt before anything is searched. Sarvam 105B sees the message, an outline of the notes
  and the last doubts, and returns a clear question, whether it is about one thing or the whole lecture, the page it names, and
  the language. If that reply is unusable, the doubt is used as typed.
- `backend/app/formulas.py` keeps three forms of every formula: LaTeX, which KaTeX draws in the browser, plain symbols for
  Prism and translation, and words for speech. A formula that cannot be drawn is shown in plain characters.
- `backend/app/search.py` picks the 8 best parts of long notes for a doubt. It merges BM25 keyword ranking with embedding
  ranking (reciprocal rank fusion) and always keeps a part whose heading the student names. If embeddings fail, keywords
  still work.
- Prism checks every statement of an answer against the passage it cites, or against the notes as a whole. Background from general
  knowledge is kept only if Prism takes it to be correct and the notes don't say the opposite. If the model gives a wrong passage number, our code tries the closest passage too, and Prism must still approve it.
- Prism marks each viva point as covered, partial or missed. Our code works out the score and writes the feedback. If
  Prism has no clear favourite, the point is shown as "Couldn't judge" and left out of the score.
- `backend/app/connector.py` offers the same features to AI agents over MCP. It shares the notes, the checks and the daily limit with the website.
- `backend/app/store.py` keeps everything in memory, apart for each visitor. A random secret in a cookie that scripts cannot read says who the visitor is. Every request for some notes is checked against it, and somebody else's notes look the same as notes that do not exist.
- `backend/app/work.py` seals the vivas, quizzes, lessons and papers of some notes into one encrypted file. The browser keeps it and cannot read it, because it holds the answer keys. After a restart the browser hands it back, and a running mock paper goes on with the time it has left.
- `lines_of` in `backend/app/pdf.py` finds the lines on the page that hold the sentence behind each viva point. If two points share a sentence
  and only one was said, it is marked "Close". On scanned pages, the whole paragraph is marked.
- `frontend/src/cards.ts` and `Revise.tsx` keep every answered question for revision. Mistakes are due at once, right answers after 1, 3, 7, 16 and 35 days. This runs in the browser and makes no Sarvam calls. Mistakes can be printed.
- `frontend/src/plan.ts` works out the study plan from the date, the pages and the answers so far. It calls no model.
- `frontend/src/memory.ts` remembers the notes in the student's browser. A refresh brings back the work, even a running mock paper. After a server restart the notes and the work on them are put back, and text read from a scan is not paid for twice.
- `backend/app/accounts.py` and `frontend/src/sync.ts` add optional accounts. Google confirms who the student is, and Postgres keeps the same records as the browser. Studying never waits for them. Only the first name, the Google ID and a hash of the sign-in are stored with the notes, and a student can delete everything.
- `frontend/src/chats.ts` saves each chat in the browser. A student can reopen a past chat with its notes or start a new one. The start and the latest part of the open chat go with each question, so "but why?" is understood.

## Sarvam products used

| Product | Used for |
| --- | --- |
| Sarvam 105B (`sarvam-105b`) | Understanding doubts in any wording, and writing questions, answers, quizzes and lesson scripts |
| Sarvam Prism (`sarvam-prism`) | Checking citations and quiz keys, checking facts that are not in the notes, and marking viva answers |
| Token Factory (`embeddinggemma-2`, an open embedding model) | Finding the right part of long notes, also when a Hindi doubt meets English notes, and spotting reworded repeats in a mock paper |
| Saaras (`saaras:v4`, `codemix`) | Viva and mock paper answers, where the exact words are marked. Also spoken doubts, if Dictate fails |
| Dictate | Spoken doubts. It drops "um" and changes of mind, and spells terms as in the notes |
| Voice Agents | Spoken calls with the tutor, who gets the parts of the notes about the latest question |
| Content Studio (Dubbing API) | Saying half a minute of a class recording in another Indian language, with subtitles |
| Bulbul (`bulbul:v4-flash`) | Reading questions, feedback and answers aloud, and narrating lessons |
| Sarvam Translate (`mayura:v1`) | Doubts, viva and quizzes in other languages, and English parts of Hindi replies |
| Document AI (Parse) | Scanned pages, and questions photographed from a book |
| Cowork | Its agent takes a viva from the notes and marks it, through the app's [connector](#use-it-from-an-agent) |

## Results

These doubt results are from before 25 December. Since then the app also understands loosely worded doubts and answers from general
knowledge when the notes don't cover something, so the refusal numbers below no longer describe it.

**Doubts.** We asked the 72 held-out questions from our earlier project before and after bringing its search design over
(23 December 2026, live API, one run each, two questions at a time). The long PDF is the same notes hidden among 110 pages
of unrelated text. Settings were tuned on the separate `dev` questions only.

| | Long PDF, before | Long PDF, after | Short PDF, before | Short PDF, after |
| --- | --- | --- | --- | --- |
| Answer cites a right page | 32 of 50 | **47 of 50** | 33 of 50 | **44 of 50** |
| Every needed page cited | 27 of 50 | **45 of 50** | 30 of 50 | **43 of 50** |
| Wrongly said "not in your notes" | 6 of 50 | 2 of 50 | 3 of 50 | 4 of 50 |
| Failed with an error, all questions | 12 of 72 | 1 of 72 | 14 of 72 | 2 of 72 |
| Off-topic questions refused | 14 of 14 | 14 of 14 | 14 of 14 | 14 of 14 |
| Vague questions not guessed at | 8 of 8 | 7 of 8 | 8 of 8 | 8 of 8 |
| Median time for an answer | 1.10 s | **0.68 s** | 0.90 s | **0.69 s** |

This checks citations, not whether every sentence is right. The notes are synthetic and the questions follow templates, so
real notes may do worse. Most remaining misses ask about the axis of a drawn figure. Indexing took 5.7 s for the long PDF
and 0.9 s for the short one, once per upload. Every answer is in `eval/results/`. To run it again, which spends credits:

```bash
(cd backend && .venv/bin/python ../eval/bench_doubts.py --set dev)
```

Later the same day we made the fact check stricter, after it let one wrong word through on a real textbook chapter. A rerun
of the short PDF gave 45 of 50 on a right page, 43 of 50 with every page, 1 wrongly refused, 4 errors in 72 and a median of
0.82 s. The long PDF was not rerun.

**Viva marking.** We wrote 40 answers to ten questions on the sample notes, so that the right marks were known before the run: complete answers,
answers that leave points out, wrong answers, and answers in Hindi and English mixed. Together they have 96 points to mark (26 December 2026,
live API, one run).

| The answer | Marked as said | Marked as missed | "Couldn't judge", so not counted |
| --- | --- | --- | --- |
| states the point (48) | **47** | 0 | 1 |
| leaves it out or gets it wrong (48) | 0 | **47** | 1 |

The answers are clear and typed, the notes are short, and none of them is half right, so real spoken answers will be harder. The marks were not compared
with a teacher's. The answers are in `eval/viva_answers.jsonl` and every mark is in `eval/results/viva.json`. To run it again, which spends credits:

```bash
(cd backend && .venv/bin/python ../eval/bench_viva.py)
```

**Mixed Hindi and English.** Students rarely answer in clean sentences, so we wrote 60 more answers on ten other pages (27 December 2026, live
API). They are Hinglish in English letters, Hindi script with English terms, and rambling answers such as "Haan toh, matlab, inputs ko weights se guna karo".

| The answer | Points | Marked as said | Marked as missed | "Couldn't judge" |
| --- | --- | --- | --- | --- |
| states the point | 76 | **74** | 0 | 2 |
| leaves it out or gets it wrong | 34 | 0 | **33** | 1 |
| is too vague to count | 22 | 0 | **19** | 3 |

No point got a wrong mark. These answers are typed too, so mistakes in hearing are not part of this test. The answers are in
`eval/viva_hinglish.jsonl` and every mark is in `eval/results/viva_hinglish.json`.

```bash
(cd backend && .venv/bin/python ../eval/bench_viva.py --answers ../eval/viva_hinglish.jsonl)
```

## Scaling

The first limit is not this server. It is Sarvam's rate limit, about 60 writing calls a minute for one account, and one
doubt needs two writing calls, a short one to understand it and one to answer it. A bigger server or more servers do not raise it.

`backend/app/pace.py` is a queue in front of Sarvam. Before it, a crowd got errors. Now later calls wait for their turn, and
a queue that is too long is refused at once. Pages that need no model use no thread, so waiting requests do not hold them up.

`eval/load_test.py` measures this with a fake Sarvam that has the same limits and 2.5 second replies. It does not measure
the live API. Everyone asks one doubt at the same moment, on an 8-core laptop:

| Students | Answered without the queue | Answered with the queue | Typical wait with the queue |
|---|---|---|---|
| 50 | 50 | 50 | 4 s |
| 100 | 20 | 100 | 61 s |
| 200 | 0 | 190 | 132 s |

- **Students at the same time** also depends on memory. One set of notes takes about the size of its PDF plus 1.5 MB. The free Render
  setup keeps 200 MB, which is an estimate of 80 students with 1 MB PDFs, 17 with 10 MB ones, or 7 with 25 MB ones. Above that, the notes unused for the
  longest time leave the server. The student's browser adds them again, but open questions are lost.
- **Vertical scaling** (a bigger server) works today: raise `MAX_NOTES_MB` for more memory and `THREADS` for more waiting requests.
- **More calls** need a higher Sarvam plan. Then raise `CHAT_PER_MINUTE`, `JUDGE_PER_MINUTE` and `EMBED_PER_MINUTE`.
- **Horizontal scaling** (more servers) is designed but not built. Notes and answers live in one server's memory, so today only one
  copy can run. The steps are: move `store.py` to Redis and the PDFs to file storage, move the queue and the visitor limits to
  Redis so that all copies share them, then put a load balancer in front. The routes only use `Store`, but they change the
  objects it returns, so each change would have to be saved back.

## Limitations

- A video lesson shows pages, titles and captions, not generated pictures or animation. Saving one takes as long as playing it.
- The study plan shares out pages, not hours, and a long page counts the same as a short one. On a day with many pages, answers on half
  of them finish the day, and the others then count as covered.
- A mock paper takes 10 to 50 seconds to write. It can have fewer questions than planned when some fail the checks, and its
  marks are then lower than 20, 40 or 60. Marks are not a rank or a predicted exam score.
- Prism and 105B can both be wrong. Checking lowers the chance of a bad citation or mark but does not remove it.
- Translations are not checked against the page. The original answer is.
- Scans are read up to 20 pages at a time, and each page is billed. Pictures and graphs are left out, because the text
  Document AI returns for them is a description, not something written on the page.
- For long notes, a doubt is answered from the 8 best parts, about a page each. A question about the whole lecture reads
  up to about 20,000 characters, spread evenly over the pages.
- Background marked "Not in your notes" has no page to check it against. Prism judges it, and Prism can be wrong.
- GitHub links work for public repos only. GitHub allows 60 open requests an hour from one server and a repo takes 2, so a
  busy public server can open about 30 repos an hour.
- Links work for public pages with their text in the HTML. Pages behind a login, paywall or bot check, pages built only by
  JavaScript, and videos don't work. Tables and pictures on web pages are left out.
- Malayalam and Odia use a general voice, because Bulbul v4 Flash has no voice made for them.
- A spoken answer can take 90 seconds and a spoken doubt 28. The speech-to-text call accepts 30 seconds, so a longer answer is cut at
  the pauses and heard in pieces. If someone talks without any pause, a word at a cut can be lost.
- Recording needs `localhost` or an `https` address. Browsers block the microphone on plain `http` sites.
- Notes open only in the browser that added them, or on the devices of one account. There is no link to share notes with a friend yet. AI agents send no cookie, so an agent's notes are protected only by their random ID.
- Progress from two devices is added up, also when one was offline. If the exam day was changed on one of them, the plan saved first in the account is kept.
- Revision notes on long PDFs are written from an even sample of the pages, and the app says how many.
- The browser keeps a copy of the PDF. On a shared computer, tick "This is a shared computer" first: then nothing is written to the disk, and closing the tab or pressing Finish and clear removes it. The PDF is then only in memory, so after a refresh it cannot be added again if the server restarts.
- Work is brought back after a restart only in the browser it was done in, and only while the server has the same Sarvam key. An answer that is being marked at that moment has to be sent again.
- Without signing in, chats stay in one browser. An account holds 60 MB. The last 60 chats and the last 8 sets of notes are kept.

## AI assistance

Claude Code (Claude Opus 5.6) helped plan, write and test the code. The team reviews and commits it.
