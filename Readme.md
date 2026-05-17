# JanSetu — Civic Grievance Management Portal

<div align="center">

### Surat Municipal Corporation · Smart City Mission, Government of Gujarat

**JanSetu** *(Bridge to the People)* is a full-stack AI-powered civic grievance management system. Citizens submit complaints through a guided portal — an AI pipeline instantly classifies, verifies, and routes each one to the correct department with zero manual triage.

`FastAPI` `LangChain` `Groq LLaMA 3.3` `HuggingFace` `CLIP` `SQLite` `JWT` `Twilio`

</div>

---

<!-- [SCREENSHOT HINT: Full-width screenshot of the citizen portal — navy header with JanSetu branding, 4 nav tabs visible, and the complaint form with step numbers. Take at 1280px browser width. This is your hero image.] -->
![JanSetu Citizen Portal](screenshots/citizen-portal.png)

---

## What is JanSetu?

Municipal corporations across India handle thousands of citizen grievances daily — broken roads, water outages, garbage, encroachments — mostly through manual phone calls and paper logs. JanSetu replaces this with a structured digital system where:

- **Citizens** submit complaints with photos, voice notes, and GPS location, and track resolution in real time
- **Officers** receive pre-classified, AI-summarised complaints routed directly to their department
- **Admins** manage the full pipeline — assignments, SLA enforcement, department analytics, officer workload

Every complaint goes through an AI triage pipeline that runs automatically in the background — no human needs to read and sort complaints before they reach the right desk.

---

## Features

### 🏛️ Citizen Portal
| Feature | Detail |
|---|---|
| Complaint submission | 10 categories across 6 city zones — Roads, Water, Sanitation, Electricity, Safety, Drainage, Parks, Building, Health, Transport |
| Photo evidence | Up to 3 photos from gallery or camera; AI verifies they match the complaint |
| Voice notes | Up to 60 seconds of audio attached to the complaint |
| GPS detection | One-tap coordinate capture |
| Complaint tracking | Full lifecycle timeline — Submitted → Verified → Classified → Assigned → In Progress → Resolved → Closed |
| SMS confirmation | Instant acknowledgement with complaint ID and SLA deadline |
| Public dashboard | Live city-wide statistics, zone breakdowns, SMC notices |

### 👮 Officer Dashboard
| Feature | Detail |
|---|---|
| Department-scoped view | Officers only see complaints routed to their department |
| AI summary | Pre-generated 2-line summary so officers don't read raw text |
| Status updates | Move complaints through the lifecycle with notes |
| Resolution photos | Upload proof-of-fix; AI re-verifies the resolution image |
| Audit trail | Every action logged with timestamp and actor |

### 🔐 Admin Dashboard
| Feature | Detail |
|---|---|
| Full complaint control | View, filter, assign, close across all departments and zones |
| Officer assignment | Manually assign complaints to specific officers |
| Department analytics | Resolution rate, SLA breach count, volume by department |
| Officer workload | Open vs. resolved count per officer |
| SLA escalation | Trigger breach check; overdue complaints auto-escalate |

---

## How It Works

```
Citizen submits complaint
         │
         ▼
  ┌─────────────┐
  │  FastAPI    │  Saves complaint → returns complaint number instantly
  │  Backend    │  Sends submission SMS to citizen
  └──────┬──────┘
         │ background thread (non-blocking)
         ▼
  ┌─────────────────────────────────────────────────────────┐
  │                    AI TRIAGE PIPELINE                   │
  │                                                         │
  │  ① CLASSIFY          HuggingFace BART-MNLI             │
  │                       Zero-shot across 10 categories    │
  │                       Cross-checks citizen's selection  │
  │                       Detects severity from keywords    │
  │                                                         │
  │  ② VERIFY IMAGE      HuggingFace CLIP                  │
  │                       Scores image vs complaint text    │
  │                       Flags mismatches for review       │
  │                                                         │
  │  ③ AGENT             LangChain + Groq LLaMA 3.3        │
  │                       Officer summary (2 sentences)     │
  │                       Citizen SMS (≤160 chars)          │
  │                       Sub-task decomposition            │
  │                       Department routing note           │
  │                                                         │
  │  ④ UPDATE DB         Status: submitted → verified       │
  │                               → classified              │
  │     SEND SMS         AI-generated acknowledgement       │
  └─────────────────────────────────────────────────────────┘
         │
         ▼
  Officer sees pre-classified, summarised complaint
  routed to the correct department dashboard
```

### Complaint Lifecycle

```
  [Submitted] ──AI──▶ [Verified] ──AI──▶ [Classified] ──Admin──▶ [Assigned]
                                                                       │
  [Closed] ◀──Admin── [Resolved] ◀──Officer── [In Progress] ◀─────────┘
```

Each transition is logged in `lifecycle_logs` with timestamp, note, and actor (system / ai / officer ID).

### SLA Policy

| Severity | Deadline | Triggered by |
|---|---|---|
| 🔴 Critical | 4 hours | Live wire, burst main, collapsed road, open manhole |
| 🟠 High | 24 hours | No water supply, large pothole, blocked drain |
| 🟡 Medium | 3 days | Garbage not collected, broken streetlight |
| 🟢 Low | 7 days | Minor crack, overgrown park, bench repair |

Breaches are auto-detected and escalated on cron or manual trigger.

---

<!-- [SCREENSHOT HINT: Track Status tab for a complaint that's been through the AI pipeline. Scroll to show both the blue "🤖 AI Verification Results" panel (AI category, confidence %, severity, AI summary text) AND the lifecycle timeline dots below it — all in one frame. This is the most technically impressive view in the project.] -->
![AI Triage Results + Lifecycle](screenshots/ai-triage-and-lifecycle.png)

---

## Project Structure

```
JanSetu/
├── .vscode/
├── backend/
│   ├── __pycache__/
│   ├── app/
│   │   ├── ai/
│   │   │   ├── agent.py
│   │   │   ├── classifier.py
│   │   │   ├── image_verifier.py
│   │   │   └── pipeline.py
│   │   │
│   │   ├── models/
│   │   │   ├── database.py
│   │   │   ├── schemas.py
│   │   │   └── tables.py
│   │   │
│   │   ├── routes/
│   │   │   ├── analytics.py
│   │   │   ├── auth.py
│   │   │   └── complaints.py
│   │   │
│   │   └── services/
│   │       ├── auth_service.py
│   │       ├── complaint_service.py
│   │       └── notification_service.py
│   │
│   ├── logs/
│   ├── uploads/
│   ├── .env
│   ├── .env.example
│   ├── jansetu.db
│   ├── main.py
│   └── requirements.txt
│
├── env/
├── admin/
│   └── dashboard.html
│
├── officer/
│   └── dashboard.html
│
├── index.html
└── Readme.md
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | FastAPI, Python 3.11, Uvicorn |
| **Database** | SQLite |
| **Auth** | JWT · python-jose · bcrypt · passlib |
| **AI — Text Classification** | HuggingFace Inference API · `facebook/bart-large-mnli` |
| **AI — Image Verification** | HuggingFace CLIP · `openai/clip-vit-base-patch32` |
| **AI — Triage Agent** | LangChain · Groq · `llama-3.3-70b-versatile` |
| **Notifications** | Twilio SMS REST API |
| **Frontend** | Vanilla HTML · CSS · JavaScript (zero build dependencies) |

---


## Future Work

- 🔊 **Voice note transcription** — Whisper API to convert recorded audio into searchable text
- 🌐 **Gujarati / Hindi NLP** — multilingual complaint classification and agent responses
- 📧 **Email notifications** — SendGrid integration alongside SMS
- 🗺️ **Map view** — GPS-plotted complaints on a city zone map for officers
- 📊 **Live dashboard** — replace mock stats with real-time DB queries on the public dashboard
- 🔔 **Push notifications** — in-app alerts when complaint status changes

---

<div align="center">


*Built for Surat Municipal Corporation — Smart City Mission, Government of Gujarat*

</div>