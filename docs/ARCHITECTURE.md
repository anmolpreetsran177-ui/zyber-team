# Zyber Autonomous AI Agency — System Architecture

Zyber is a **$0-cost, open-source autonomous AI agency** built in Python (`aico`), controlled remotely from an iPhone via Telegram (`@Zyberteam_bot`), and powered by GitHub Actions compute + GitHub Pages static hosting.

---

## High-Level Architecture

```
[iPhone / Telegram @Zyberteam_bot]
         │
         ▼
[GitHub Actions: telegram-poller.yml]  ──►  [SQLite Shared Memory: data/aico.db]
         │                                     ├── tasks, messages, kv, fts5, ledger, schedules
         │                                     ├── approval_gates (money, outreach, access, publish)
         │                                     ├── clients, projects, revisions, performance_metrics
         │                                     └── video_jobs
         ▼
[Orchestrator (aico/orchestrator.py) & TaskBus (aico/bus.py)]
         │
         ├──► 13-Role Agency Workforce (aico/agents/)
         │      Manager, Researcher, Strategist, Scriptwriter, Visual Director,
         │      Video Producer, Editor, Quality Controller, Publisher*, Marketing*,
         │      Client Manager*, Analytics, Finance*
         │      (* = gated behind aico/approvals.py)
         │
         ├──► Video Production Studio (aico/video/)  ──►  [GitHub Actions: render-video.yml]
         │      scriptgen -> Piper TTS -> faster-whisper -> ASS captions (9:16, 16:9, 1:1)
         │      -> Semantic Visual Gate (Wikipedia + Wikimedia + Openverse + Era + dHash + Gemini Vision)
         │      -> FFmpeg Ken Burns + xfade + EBU R128 -> Dual Tech+Creative QC
         │      -> credits.json + qc_report.json + MP4 Artifact
         │
         └──► Client Operations & Static Dashboard (aico/agency/ + docs/)
                Onboarding -> 9-stage Project Tracker -> Revisions -> Delivery Packager
                -> Real-Data Performance Report -> dashboard.json -> GitHub Pages
```

## Zero-Cost Infrastructure Stack
- **LLM & Vision:** Google Gemini free tier (`gemini-3.5-flash-lite`), OpenAI-compatible fallback, offline `MockLLM` for CI.
- **TTS & ASR:** Local Piper ONNX TTS (`en_US-ryan-medium`) + `faster-whisper` (`tiny.en`, CPU int8).
- **Video & Framing:** FFmpeg + OpenCV Haar-cascade face tracking + Pillow + NumPy.
- **Licensed Visuals:** Wikipedia archival media, Wikimedia Commons, Openverse — filtered strictly to commercial-safe licenses (`CC0`, `PD`, `CC-BY`, `CC-BY-SA`).
- **Compute & Hosting:** GitHub Actions (`ubuntu-latest`) + GitHub Pages (`https://anmolpreetsran177-ui.github.io/zyber-team/`).
- **Database:** SQLite (WAL mode + FTS5) persisted via Actions cache.
