# System design

How Sarvam Tutor is built: first the big pieces (high-level design), then what is inside them (low-level design).
The diagrams describe the code as it is now. Things that are only planned say so.

## What it has to do

- Answer, ask and mark **only from the student's notes**, and show the page behind every statement.
- Work by voice and text in 11 languages.
- Keep a student's place after a refresh or a server restart, without an account. An optional account adds the same on other devices.
- Stay up when many students ask at once, on a small server and one Sarvam account.

---

## High-level design

### The pieces

```mermaid
flowchart LR
    subgraph Browser["Student's browser"]
        UI["React app<br/>doubts, lesson, viva, quiz, paper, revise"]
        Local[("Browser storage<br/>PDF, chats, progress, revision cards")]
        UI <--> Local
    end
    subgraph Server["One FastAPI server"]
        API["API routes<br/>visitor limits"]
        Study["Study features<br/>write, check, retry"]
        Search["Search<br/>keywords + meaning"]
        Store[("Memory<br/>notes and answers")]
        Queue["Queue<br/>calls per minute"]
        API --> Study
        API --> Store
        Study --> Search
        Study --> Queue
        Search --> Queue
    end
    subgraph Sarvam["Sarvam APIs"]
        Write["105B writes"]
        Check["Prism checks and marks"]
        Embed["EmbeddingGemma 2 finds"]
        Voice["Saaras and Dictate hear, Bulbul speaks"]
        More["Mayura translates, Document AI reads scans"]
        Agent["Voice Agent talks with the student"]
    end
    UI -- "/api" --> API
    API -- "only when signed in" --> Accounts[("Postgres<br/>one private shelf per student")]
    API -- "who is this?" --> Google["Google sign-in"]
    API -- "website, paper or GitHub link" --> Web["Public web"]
    Queue --> Write & Check & Embed
    Study --> Voice & More
    Helper["The student's AI agent"] -- "/mcp" --> API
    API -- "asks for the address of one call" --> Agent
    UI <-- "speech, during a call" --> Agent
```

A call is the one time the browser talks with Sarvam directly. Our server keeps the key: it checks the daily limit, asks Sarvam
for the address of a new call, and hands only that address to the page. The page sends the agent the parts of the notes
that matter most, because the agent cannot search them. Relaying the sound through our server would add delay to every sentence.

### What happens when a student asks a doubt

```mermaid
sequenceDiagram
    actor S as Student
    participant A as API
    participant F as Search
    participant W as Sarvam 105B
    participant P as Sarvam Prism
    S->>A: question
    A->>F: find the best 8 parts of the notes
    F-->>A: numbered passages
    par write
        A->>W: answer, with a passage number for each statement
        W-->>A: draft
        A->>P: does this passage state this?
        P-->>A: yes or no for each statement
    and check the topic
        A->>P: do the notes cover this doubt?
        P-->>A: full, brief or none
    end
    alt the notes do not cover it
        A-->>S: "Your notes don't cover this"
    else
        A-->>S: proven statements, each with its page
    end
```

### Main decisions

| Decision | Why | What it costs |
|---|---|---|
| One model writes and a second one checks | A model is a poor judge of its own work | More calls for each answer |
| The model cites a passage number, never a quote | The quote shown is always the page's real text | A wrong number has to be caught and corrected |
| Our code counts the marks, not a model | The same marking always gives the same score | Marks are only covered, partly covered or missed |
| Notes are kept in memory, not in a database | Simple and fast, and nothing is stored for long | Only one server can run, and a restart clears it until the browsers bring their part back |
| The browser keeps its own copy | Survives a restart without an account | Progress stays on one device for guests |
| The work on the notes is kept in the browser too, sealed by the server | The free host has no disk that lasts, and answer keys must stay hidden | A new Sarvam key makes old sealed files unreadable |
| Notes belong to a secret cookie, not to whoever knows their id | Guests are protected without signing in | Notes cannot be shared with a link |
| Accounts are optional and only sync that copy | Anyone can try the app at once, and studying goes on if the database is away | Progress has to be kept for each device and added up |
| Agents get the same features through one more address, without a sign-in | An agent gets the same checks and page numbers as the website | Agents share one limit per minute and the daily limit |
| Calls to Sarvam wait in a queue | A crowd waits instead of getting errors | Some answers take over a minute at peak |

### Growing

Built: a call queue, visitor limits, and pages that stay quick while others wait for a model. **Planned, not built:** several servers.

```mermaid
flowchart LR
    U["Students"] --> LB["Load balancer"]
    LB --> S1["Server 1"] & S2["Server 2"] & S3["Server 3"]
    S1 & S2 & S3 --> R[("Redis<br/>answers, limits, queue")]
    S1 & S2 & S3 --> F[("File storage<br/>PDFs")]
    S1 & S2 & S3 --> V["Sarvam APIs"]
```

More servers help only after Sarvam's limit is raised, because that limit is reached first. The measurements are in the
[README](README.md#scaling).

---

## Low-level design

### Modules

Each arrow means "uses". The features never call Sarvam directly: they use the `Sarvam` interface, so tests can swap in a fake one.

```mermaid
flowchart TD
    main["main.py<br/>routes"] --> limits["limits.py<br/>visitor limits"]
    main --> store["store.py<br/>documents"]
    main --> features
    main --> clips["clips.py<br/>cuts class recordings"] --> sarvam
    main --> pieces["pieces.py<br/>cuts long answers at a pause"] --> sarvam
    main --> web["web.py, github.py<br/>links to notes"]
    main --> connector["connector.py<br/>tools for AI agents"] --> features
    subgraph features["Features"]
        paper["paper.py"] --> quiz["quiz.py"]
        paper --> viva["viva.py"]
        lesson["lesson.py"] --> tutor["tutor.py"]
        summary["summary.py"] --> tutor
    end
    features --> llm["llm.py<br/>write, check, retry"]
    features --> search["search.py"]
    llm --> sarvam["sarvam.py<br/>the only file that calls Sarvam"]
    search --> sarvam
    sarvam --> pace["pace.py<br/>queue"]
    web --> pdf["pdf.py<br/>pages, blocks, passages"]
    llm --> pdf
```

### Data

```mermaid
classDiagram
    class Store {
        +add(name, data, pages) Document
        +get(id) Document
        +remove(id)
    }
    class Document {
        id
        name
        data
        pages
        notes
    }
    class VivaTurn {
        question
        answer
        grade
        followed
    }
    class QuizTurn {
        question
        choice
    }
    class DoubtTurn {
        doubt
        texts
    }
    class Paper {
        mcqs
        written
        started
        result
        lock
    }
    class Sarvam {
        <<interface>>
        +json()
        +probability()
        +choose()
        +embed()
        +transcribe()
        +speak()
        +translate()
        +read_scan()
    }
    class SarvamClient
    class FakeSarvam
    Store "1" o-- "up to 500 MB" Document
    Document "1" *-- "many" VivaTurn
    Document "1" *-- "many" QuizTurn
    Document "1" *-- "many" DoubtTurn
    Document "1" *-- "many" Paper
    Document "1" *-- "many" Lesson
    Document "1" *-- "many" Summary
    Sarvam <|.. SarvamClient
    Sarvam <|.. FakeSarvam
```

When the store is full, the notes that were not used for the longest time go first.

### Write, check, retry

Everything 105B writes goes through this loop in `llm.write`.

```mermaid
flowchart TD
    A["Ask 105B for JSON"] --> B{"Fits the schema?"}
    B -- no --> R
    B -- yes --> C{"Our checks pass?<br/>real passage numbers, no repeats, plain text"}
    C -- no --> R
    C -- yes --> D{"Prism agrees with the page?"}
    D -- no --> R
    D -- yes --> E["Translate if needed, then show"]
    R["Tell the model what was wrong"] --> T{"3 tries used?"}
    T -- no --> A
    T -- yes --> X["Say that it could not be written"]
```

For doubts, lessons and revision notes, statements that fail Prism are left out one by one, and the loop repeats only when too few are left.

### A mock paper

The server keeps the clock and the answers, so changing the page in the browser gains nothing.

```mermaid
stateDiagram-v2
    [*] --> Written: write
    Written --> Running: start
    Running --> Running: start again, same clock
    Running --> Marked: hand in, or time is up
    Marked --> Marked: hand in again, same result
    Marked --> Written: sit it again
```

### Rules in the code

| Part | Rule | File |
|---|---|---|
| Search | BM25 keyword order and embedding order are merged by rank. If embeddings fail, keywords still work | `search.py` |
| Queue | Remember the time of the last N calls. A new call may go 60 seconds after the oldest. Refuse if the wait is over 70 seconds | `pace.py` |
| Viva marks | Covered 1, partly 0.5, missed 0. An uncertain point is left out of the score | `viva.py` |
| Quiz key | Prism answers the question without seeing the key. If it disagrees, the question is thrown away | `quiz.py` |
| Same question twice | Two questions with a similarity of 0.89 or more count as one | `paper.py` |
| Revision | A mistake is due at once. Right answers return after 1, 3, 7, 16 and 35 days | `cards.ts` |

### API

Paths that start with a slash alone, such as `/scan`, come after `/api/documents/{id}`.

| Path | What it does |
|---|---|
| `POST /api/documents`, `POST /api/documents/link` | Add a PDF or a link |
| `POST /scan` | Read scanned pages |
| `GET /session`, `DELETE` | Bring back the student's work, or forget the notes |
| `POST /doubts` | Answer a doubt |
| `POST /read-photo` | Read a photographed question, for the student to check |
| `GET /study-pages` | The pages a study plan is made of, with their headings. It calls no model |
| `POST /questions`, then `/answer` (speech) or `/typed`, `/grade`, `/follow-up` | One viva question from start to follow-up |
| `POST /quiz`, then `/quiz/{q}/answer` | Write a quiz, answer one question |
| `POST /papers`, then `/start`, `/hand-in`, `/again` | A mock paper |
| `POST /lessons`, `POST /summaries` | A video lesson, one-page revision notes |
| `GET /report` | Progress for each page |
| `GET /work`, `PUT /work` | The sealed file with vivas, quizzes, lessons and papers, and putting it back |
| `POST /api/leave` (the whole path) | Forget this browser and all its notes |
| `POST /mcp` (the whole path) | Tools for AI agents. Each request stands alone |

Errors always look like `{"error": {"code": "...", "message": "..."}}`. The message is written for the student.

### When something fails

| Problem | What the student sees |
|---|---|
| The server restarted | The browser puts the notes and the work back and repeats the request. A mock paper goes on |
| Somebody opens the address of another student's notes | The same answer as for notes that do not exist |
| No connection while sending a recording | The recording is kept, with "Send the same recording" |
| The connection drops during a mock paper | The clock runs on, the answers are saved, and the paper is handed in when it is back |
| Marking a paper fails | Nothing is stored, so the same answers can be handed in again |
| The model writes something the page does not support | It is left out, or the app says it could not write it |
| Sarvam has no credits, or the queue is full | A clear message, not a blank page |
| A link leads to a private machine | The link is refused, also after a redirect |
