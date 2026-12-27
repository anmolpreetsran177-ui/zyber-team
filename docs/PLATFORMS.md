# Zyber Multi-Platform Support & Official API Guide

**Budget:** $0.00 (100% free & policy-compliant — zero unofficial scrapers or automation workarounds)  
**Publishing Policy:** **Owner approval is mandatory** before publishing to any platform.

---

## 1. Platform Export Presets (Built & Tested)

Zyber generates a complete, ready-to-upload **export bundle** per platform via `aico/video/platforms.py` (and Telegram `/export_platform <project_id> <platform|all>`):
- `video.mp4` — resolution, aspect ratio, FPS, max duration, and bitrate tailored to the platform
- `caption.txt` — copy-paste title, description, hashtags, and safe-zone notes with platform length limits enforced
- `thumbnail.jpg` — clean cover frame extracted at 25% of duration
- `metadata.json` — structured manifest with preset details and approval gate status

| Platform | Aspect | Resolution | Max Dur | Bitrate | Safe Zone (T/B/L/R px) | Caption Limit | Hashtags | Auto-Publish? |
|---|---|---|---:|---|---|---:|---:|---|
| **YouTube Shorts** | 9:16 | 1080×1920 | 60s | 8M / 192k | 140 / 350 / 80 / 110 | 100 title / 5,000 desc | 5 | Yes (approval-gated OAuth) |
| **YouTube (16:9)** | 16:9 | 1920×1080 | 12h | 10M / 192k | 60 / 85 / 120 / 120 | 100 title / 5,000 desc | 5 | Yes (approval-gated OAuth) |
| **Instagram Reels** | 9:16 | 1080×1920 | 90s | 6M / 128k | 210 / 380 / 80 / 120 | 2,200 caption | 10 | Manual bundle (approval-gated) |
| **TikTok** | 9:16 | 1080×1920 | 180s | 6M / 128k | 150 / 420 / 80 / 140 | 2,200 caption | 6 | Manual bundle (approval-gated) |
| **Facebook Reels** | 9:16 | 1080×1920 | 90s | 6M / 128k | 180 / 360 / 80 / 120 | 255 title / 2,200 desc | 5 | Manual bundle (approval-gated) |
| **LinkedIn Video** | 1:1 | 1080×1080 | 10m | 5M / 128k | 70 / 110 / 70 / 70 | 100 title / 3,000 post | 5 | Manual bundle (approval-gated) |

---

## 2. Official Free API Requirements (Honest Breakdown)

1. **YouTube (YouTube Data API v3 — `videos.insert`)**
   - **Cost:** Free (10,000 quota units/day; each upload uses 1,600 units = up to 6 uploads/day).
   - **Requirements:** Free Google Cloud project + OAuth 2.0 credentials. Unverified apps can only upload as **Private** until Google OAuth verification (free review with privacy policy).
   - **Zyber Status:** Integrated; always gated behind owner approval.
2. **Instagram Reels (Instagram Graph API — Content Publishing API)**
   - **Cost:** Free.
   - **Requirements:** Must use an **Instagram Business or Creator account** linked to a **Facebook Page**; Meta Developer App; **Meta App Review** for `instagram_content_publish` & `pages_read_engagement` (screencast + privacy policy); video must be served from a public HTTPS URL for Meta's servers to pull. Rate limit: 50 posts/24h.
   - **Zyber Status:** Manual upload via export bundle (no unofficial automation).
3. **TikTok (TikTok Content Posting API v2)**
   - **Cost:** Free.
   - **Requirements:** TikTok Developer App + **App Audit / Review** for `video.publish` (Direct Post) with strict UX consent disclosures (privacy level, duet/stitch/comment toggles). Unaudited apps can only post to private test accounts or send drafts to the creator's TikTok Inbox (`video.upload`).
   - **Zyber Status:** Manual upload via export bundle (no unofficial automation).
4. **Facebook Reels (Facebook Graph API — Reels Publishing API)**
   - **Cost:** Free.
   - **Requirements:** **Facebook Page** only (personal profiles are not supported); Meta Developer App; **Meta App Review** for `pages_manage_posts` and `pages_read_engagement`.
   - **Zyber Status:** Manual upload via export bundle.
5. **LinkedIn (LinkedIn Videos API + Posts API)**
   - **Cost:** Free.
   - **Requirements:** LinkedIn Developer App associated with a Company Page. Personal profile posting requires the self-serve **Share on LinkedIn** product (`w_member_social`); Company Page posting requires **Community Management API** approval (`w_organization_social`). OAuth access tokens expire every 60 days.
   - **Zyber Status:** Manual upload via export bundle.
