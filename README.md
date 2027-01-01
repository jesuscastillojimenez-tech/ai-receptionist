# AI receptionist for WhatsApp, web chat and live voice

An AI agent that answers the customers of a local business, books and cancels appointments, and hands urgent cases to a
person. I designed it from scratch and built it with four Claude Code subagents working in parallel.

![Test chat with a made-up veterinary clinic](docs/img/test-chat.png)
<sub>Illustration drawn from the screen's code, with a made-up clinic and conversation.</sub>

## The problem

A small clinic or salon loses customers when nobody can answer: at night, at lunch, or while the staff is busy with
someone else. And an urgent message can wait in the same line as a question about prices.

## The solution

One assistant for WhatsApp, web chat and live voice. It checks the real calendar before it offers a time, and fixed rules
catch urgent cases before the AI even answers.

## The result

- **Built, before launch.** It works on a test WhatsApp number and by voice. It has no paying customers yet.
- **1.3 to 1.9 seconds** to start a normal spoken answer. My first version took 3.6 to 13.7.
- **More than 500 automated tests** in my current version.

**Stack:** Python, FastAPI, Next.js, React, TypeScript, PostgreSQL (Supabase), Gemini Live, Gemini and Claude APIs,
WhatsApp Cloud API, Whisper, Kokoro.

## How it works

```mermaid
flowchart LR
  W[WhatsApp] -- signed webhook --> B[FastAPI backend]
  V[Voice call in the browser] --> L[Voice service: Gemini Live] -- internal API --> B
  B -- tools --> T[Free times, book, cancel, urgent case, call back]
  B <--> M[Gemini or Claude]
  T --> D[(PostgreSQL)]
  D -- realtime --> P[Next.js panel]
```

One brain serves the three channels. Only the style changes: short messages in chat, spoken sentences on a call.

## Decisions worth reading

| Decision | Why | Where |
| --- | --- | --- |
| Urgent cases are caught by fixed rules before the AI | A model must not be the only safety net | `backend/app/services/urgencias.py` |
| Two bookings can never overlap | A lock per business, plus a database constraint | `supabase/migraciones/03_funciones.sql` |
| The model only acts through typed tools | It cannot invent a price or a free time | `backend/app/services/herramientas.py` |
| One interface for Gemini and Claude | Changing the model is a setting | `backend/app/services/ia/` |
| A person can take over any chat | The assistant stays quiet until it is given back | `backend/app/services/conversaciones.py` |
| The cost of every AI call is saved | You can see what each business spends | `backend/app/services/ia/costos.py` |

## Measured

The time from when the caller stops talking until the answer starts: 1.3 to 1.9 seconds with Gemini Live, and 3.6 to
13.7 with Whisper and Kokoro on my laptop. The measurements are in [`voz/NOTAS.md`](voz/NOTAS.md).

## How I built it with Claude Code

I planned it first and then had four subagents build it in parallel:

1. [`PLAN-RECEPCIONISTA.md`](PLAN-RECEPCIONISTA.md) is the plan, with the phases and the rules nobody may change.
2. [`CONTRATOS.md`](CONTRATOS.md) is the contract: tables, API, ports and formats. I approved it before any code existed.
3. Each subagent worked in its own folder (`supabase/`, `backend/`, `panel/`, `voz/`), with no real keys, and tested its
   part against fakes. They fit together because all four followed the same contract.
4. Each one left a `NOTAS.md` with what it tested, what was missing and what it would change. I chose which changes went in.

[`CLAUDE.md`](CLAUDE.md) holds the working rules.

## Run the tests

No keys and no network calls: WhatsApp, the database and both AI providers are faked.

```bash
cd backend && pip install -r requirements.txt && python -m pytest -q
cd supabase/pruebas && npm install && npm test   # migrations and permissions on an in-memory Postgres
```

Setup with real keys is explained in each folder's `NOTAS.md`. Every variable is listed in its `.env.example`.

## About this copy

This is the real code of the first version, from December 1, 2026. My private version is ahead of it. The clinic, its
address, phone numbers and prices are made up. Notes and screens are in Spanish because they were written for businesses in Mexico.

Copyright Jesús Bryan Castillo Jiménez. Shared so you can read and evaluate it; ask me before using it in a product.
