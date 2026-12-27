# Zyber Product Roadmap: From $0 Agency to Sellable SaaS

## Stage 1 — $0 Autonomous Agency Foundation (Completed)
- 13-role workforce + SQLite approval gates
- Dual Technical + Creative/Semantic Video QC (Gemini Vision + era + pHash + commercial license audit)
- Multi-format rendering (`9:16`, `16:9`, `1:1`) on free GitHub Actions
- Client onboarding, 9-stage project tracker, revision loop, delivery packager, real-data reporting
- Static GitHub Pages client dashboard & portfolio

## Stage 2 — First $100 to $500/mo Revenue (Manual-Assisted Agency)
- Acquire first 1–4 international clients via personalized free-trial clips (PayPal Business / Payoneer)
- Reinvest first $100–$300 into a used laptop (optional) and faster local QC iteration
- Build reusable client brand-kit presets (custom intro/outro cards, brand colors, custom fonts, logo watermark overlay)
- Add SRT export alongside burned-in ASS captions for LinkedIn/YouTube accessibility

## Stage 3 — $1,000/mo Productized Agency ($10–$30/mo Infrastructure)
- Move SQLite state to a persistent low-cost VPS or managed Postgres + Cloudflare R2 / S3 object storage for client MP4 delivery links (eliminating 14-day GitHub Artifact expiry and 50 MB Telegram cap)
- Add webhook-based client portal with per-client magic-link login so clients can preview videos, submit timestamped revision notes, and click Approve
- Add optional paid stock/voice upgrades (ElevenLabs, Pexels/Storyblocks) funded strictly by client retainers

## Stage 4 — Multi-Tenant SaaS Platform
- Self-serve client signup, brief wizard, Stripe/PayPal subscription billing
- Dedicated GPU/CPU render workers with job queue (Redis/Celery) for 10–30 minute long-form documentaries
- Direct OAuth publishing integrations (YouTube Data API, Meta Graph API) behind per-post approval toggles
- Automated analytics ingestion (YouTube Analytics API) feeding real-time retention/CTR dashboards
