# Reused code

Sarvam Tutor builds on our earlier project, [Course Companion](https://github.com/arywk40-hue/Multimodal-2026).
Everything not listed here was written for this project.

| File here | Original path | What changed |
| --- | --- | --- |
| `backend/app/pdf.py` | `backend/app/ingest/pdf.py` | Kept the PyMuPDF text-block extraction and text clean-up. Removed Docling, tables, pictures and chunking. Added page objects, upload errors, scanned pages and splitting into citable passages. |
| `backend/app/search.py` | `backend/app/retrieval.py` | Kept the design: keyword and meaning rankings merged with reciprocal rank fusion (k = 60), 8 final parts, up to 4 kept because the question names their heading, and the text normalisation. Rewritten to run in memory with BM25 and Sarvam's embeddings instead of PostgreSQL, pgvector and bge-m3. Left out the reranker, concept graph and stored runs. |
| `backend/app/tutor.py` (parts) | `backend/app/prompts/classify_query.v1.txt`, `backend/app/grounding.py` | Adapted the full / brief / none coverage levels and the brief and detailed modes. Prism decides coverage for video lessons. A doubt can add general knowledge, which is checked and marked. |
| `eval/intro_ml.pdf`, `eval/dev.jsonl`, `eval/heldout.jsonl` | `eval/gold/corpus/intro_ml.pdf`, `eval/gold/dev/rag.jsonl`, `eval/gold/heldout/rag.jsonl` | Copied unchanged. The PDF is also the app's sample notes, `frontend/public/sample-notes.pdf`. |
| `backend/app/quiz.py` (prompt only) | `backend/app/prompts/gen_question.v2.txt` | Adapted the rules about using only the passages and not pointing at text the student can't see. The rest is new. |
| `frontend/src/PdfView.tsx` | `frontend/src/PdfView.tsx` | Kept rendering one page with PDF.js. Removed region drawing, thumbnails and the reader. Highlights several passages. |
| `frontend/src/bbox.ts` | `frontend/src/bbox.ts` | Kept `bboxToRect` and `fitScale`. Added `uniqueBoxes`. |
| `frontend/src/Recorder.tsx`, `frontend/src/recording.ts` | `frontend/src/VoiceInput.tsx` | Kept the MediaRecorder flow, format list, clock and microphone error messages. Removed pausing, review, language choice and server job polling. Added the 28-second cap, level meter and resend. |
| `frontend/tsconfig.json` | `frontend/tsconfig.json` | Copied unchanged. |

Ideas reused without copying code: validating the model's JSON and retrying with the error (`backend/app/llm.py`), checking
each claim with a second model (`backend/app/grounding.py`), and listing weak topics (`backend/app/dashboard.py`).
