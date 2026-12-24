# Demo output

Zyber Team demo captures from 24 December 2026. The CLI remains `python -m aico`.

Captured on 24 December 2026 in this build environment.

No Gemini, Groq, or OpenRouter key was available, so both runs used the mock LLM.
The second run used live web search (DuckDuckGo Lite, with Wikipedia and Google News as additional sources) and mock summarization of the retrieved titles and snippets.

These outputs show Manager → Research → Manager message passing through shared memory. They are not a live LLM run.

## Offline mock demo

Command:

```bash
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=0 python -m aico demo "Find 3 trending faceless YouTube niches"
```

```
=== ZYBER TEAM DEMO ===
Goal task #1: Find 3 trending faceless YouTube niches
Provider path recorded in logs. Status: done

--- Message log ---
[1] human -> manager (goal) task=1
    Find 3 trending faceless YouTube niches
[2] manager -> manager (start) task=1
    manager started task 1
[3] manager -> research (assign) task=2
    Find 3 trending faceless YouTube niches
[4] research -> research (start) task=2
    research started task 2
[5] research -> manager (result) task=2
    Research summary for: Find 3 trending faceless YouTube niches
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original articles.
    3. Niche how-to channels in a narrow topic with recurring search interest.
    
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
    [3] Example trend: news roundups — https://news.google.com/
[6] manager -> human (result) task=1
    Manager review
    Goal: Find 3 trending faceless YouTube niches
    The Research Bot finished and reported back through shared memory.
    
    Subtask 2 [research] status=done
    Research summary for: Find 3 trending faceless YouTube niches
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original articles.
    3. Niche how-to channels in a narrow topic with recurring search interest.
    
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
    [3] Example trend: news roundups — ht

--- Subtasks ---
#2 assignee=research status=done

--- Manager summary ---
Manager review
Goal: Find 3 trending faceless YouTube niches
The Research Bot finished and reported back through shared memory.

Subtask 2 [research] status=done
Research summary for: Find 3 trending faceless YouTube niches
- Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
- Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
- Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
1. Explainers built from public tutorials and news.
2. Trend roundups that cite the original articles.
3. Niche how-to channels in a narrow topic with recurring search interest.

Citations:
[1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
[2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
[3] Example trend: news roundups — https://news.google.com/

Next step: use these cited findings as input for Business, Content, or Sales once those bots are added.
=== END DEMO ===
```

## Live search, mock summary

Command:

```bash
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=1 python -m aico demo "Find 3 trending faceless YouTube niches"
```

```
=== ZYBER TEAM DEMO ===
Goal task #1: Find 3 trending faceless YouTube niches
Provider path recorded in logs. Status: done

--- Message log ---
[1] human -> manager (goal) task=1
    Find 3 trending faceless YouTube niches
[2] manager -> manager (start) task=1
    manager started task 1
[3] manager -> research (assign) task=2
    Find 3 trending faceless YouTube niches
[4] research -> research (start) task=2
    research started task 2
[5] research -> manager (result) task=2
    Research summary for: Find 3 trending faceless YouTube niches
    - Best Faceless YouTube Niches & Channel Ideas in 2026 (100 Ideas + CPM ...: 100 faceless YouTube channel ideas across 20 niches, CPM data, affiliate-marketing picks, finance & business documentary examples, and the best AI faceless video tools for 2026. [1]
    - 40 Faceless YouTube Channel Ideas That Make Money - vidIQ: Discover 40 faceless YouTube channel ideas with real examples, plus tips for choosing a profitable niche and format without showing your face. [2]
    - 30+ YouTube Channel Ideas for 2026 (Faceless & Beginner-Friendly): Discover 30+ YouTube channel ideas for 2026, including faceless and beginner-friendly ideas, plus the tools you need to launch and grow a new channel fast. [3]
    - Top 18 Faceless YouTube Niches for 2027 (With Real RPM Data): The top 18 faceless YouTube niches for 2027 with measured RPM data, a policy risk rating for each under YouTube's inauthentic content rules, and real channel examples. [4]
    - Best Faceless YouTube Niches 2026 (Ranked by RPM + Difficulty): 15 faceless YouTube niches ranked by real RPM data, difficulty, and 2026 saturation. The 5 to start today, the 5 to avoi
[6] manager -> human (result) task=1
    Manager review
    Goal: Find 3 trending faceless YouTube niches
    The Research Bot finished and reported back through shared memory.
    
    Subtask 2 [research] status=done
    Research summary for: Find 3 trending faceless YouTube niches
    - Best Faceless YouTube Niches & Channel Ideas in 2026 (100 Ideas + CPM ...: 100 faceless YouTube channel ideas across 20 niches, CPM data, affiliate-marketing picks, finance & business documentary examples, and the best AI faceless video tools for 2026. [1]
    - 40 Faceless YouTube Channel Ideas That Make Money - vidIQ: Discover 40 faceless YouTube channel ideas with real examples, plus tips for choosing a profitable niche and format without showing your face. [2]
    - 30+ YouTube Channel Ideas for 2026 (Faceless & Beginner-Friendly): Discover 30+ YouTube channel ideas for 2026, including faceless and beginner-friendly ideas, plus the tools you need to launch and grow a new channel fast. [3]
    - Top 18 Faceless YouTube Niches for 2027 (With Real RPM Data): The top 18 faceless YouTube niches for 2027 with measured RPM data, a policy risk rating for each under YouTube's inauthentic content rules, and real channel examples. [4]
    - Be

--- Subtasks ---
#2 assignee=research status=done

--- Manager summary ---
Manager review
Goal: Find 3 trending faceless YouTube niches
The Research Bot finished and reported back through shared memory.

Subtask 2 [research] status=done
Research summary for: Find 3 trending faceless YouTube niches
- Best Faceless YouTube Niches & Channel Ideas in 2026 (100 Ideas + CPM ...: 100 faceless YouTube channel ideas across 20 niches, CPM data, affiliate-marketing picks, finance & business documentary examples, and the best AI faceless video tools for 2026. [1]
- 40 Faceless YouTube Channel Ideas That Make Money - vidIQ: Discover 40 faceless YouTube channel ideas with real examples, plus tips for choosing a profitable niche and format without showing your face. [2]
- 30+ YouTube Channel Ideas for 2026 (Faceless & Beginner-Friendly): Discover 30+ YouTube channel ideas for 2026, including faceless and beginner-friendly ideas, plus the tools you need to launch and grow a new channel fast. [3]
- Top 18 Faceless YouTube Niches for 2027 (With Real RPM Data): The top 18 faceless YouTube niches for 2027 with measured RPM data, a policy risk rating for each under YouTube's inauthentic content rules, and real channel examples. [4]
- Best Faceless YouTube Niches 2026 (Ranked by RPM + Difficulty): 15 faceless YouTube niches ranked by real RPM data, difficulty, and 2026 saturation. The 5 to start today, the 5 to avoid, and the advertiser math behind each pay grade. [5]
Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
1. Explainers built from public tutorials and news.
2. Trend roundups that cite the original articles.
3. Niche how-to channels in a narrow topic with recurring search interest.

Citations:
[1] Best Faceless YouTube Niches & Channel Ideas in 2026 (100 Ideas + CPM ... — https://outlierkit.com/resources/faceless-youtube-channels/
[2] 40 Faceless YouTube Channel Ideas That Make Money - vidIQ — https://vidiq.com/blog/post/youtube-channel-ideas-without-showing-your-face/
[3] 30+ YouTube Channel Ideas for 2026 (Faceless & Beginner-Friendly) — https://animoto.com/blog/video-ideas/best-youtube-channel-ideas-faceless
[4] Top 18 Faceless YouTube Niches for 2027 (With Real RPM Data) — https://fliki.ai/blog/best-faceless-youtube-niches
[5] Best Faceless YouTube Niches 2026 (Ranked by RPM + Difficulty) — https://stackpicks.dev/blog/best-faceless-youtube-niches-2026

Next step: use these cited findings as input for Business, Content, or Sales once those bots are added.
=== END DEMO ===
```

## What this proves

- The human goal is stored and sent to Manager.
- Manager assigns a Research subtask.
- Research writes a cited result and reports back to Manager.
- Manager reviews the result and stores the summary.
- With live search enabled, citations point at pages retrieved during the run.

Search snippets and rankings change over time. Re-running the live demo can return different URLs.

## Phase 2 multi-bot demo

Captured on 24 December 2026.

No Gemini, Groq, or OpenRouter key was available, so these runs used the mock LLM.
The live-search run used Wikipedia and Google News. DuckDuckGo returned a bot-check page during that run, and Research continued with the other sources.

### Offline pipeline

Command:

```bash
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=0 python -m aico demo "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"
```

```
=== ZYBER TEAM DEMO ===
Goal task #1: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Provider path recorded in logs. Status: done

--- Message log ---
[1] human -> manager (goal) task=1
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[2] manager -> manager (start) task=1
    manager started task 1
[3] manager -> research (assign) task=2
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[4] manager -> business (assign) task=3
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[5] manager -> content (assign) task=4
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[6] manager -> quality (assign) task=5
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[7] research -> research (start) task=2
    research started task 2
[8] research -> manager (result) task=2
    Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original articles.
    3. Niche how-to channels in a narrow topic with recurring search interest.
    
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
    [3] Example trend: news roundups — https://news.google.com/
[9] business -> business (start) task=3
    business started task 3
[10] business -> manager (result) task=3
    Business strategy for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    Idea 1: a cited explainer channel or newsletter in the researched niche.
    Idea 2: a small digital product that packages the same research into checklists.
    Idea 3: a service that turns public sources into weekly briefs for a narrow audience.
    Recommended offer: start with one free brief, then a paid checklist only after demand is checked.
    Audience: beginners who want a narrow topic explained with sources.
    First 7 days: pick one niche, publish 3 draft outlines, and record questions from public comments.
    Risks: weak demand, platform policy changes, and unsupported income claims.
    No revenue is guaranteed.
[11] content -> content (start) task=4
    content started task 4
[12] content -> manager (result) task=4
    Content draft pack for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    Status: draft, not published.
    Hook: Most faceless channels fail because they copy trends without checking sources.
    Titles:
    - 3 faceless YouTube formats worth testing
    - A source-checked niche brief
    YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
    Shorts script: 30 seconds, one claim, one citation, one next step.
    Thumbnail concepts: large title text, one simple icon, no fake income numbers.
    Instagram caption: Draft notes from this week's research. Sources in the comments.
    TikTok caption: One niche, one source, no hype.
    These are drafts for the owner to edit.
    
    Draft file: /tmp/aico-p2/content-offline/task-4.md
    Voiceover skipped. Set AICO_TTS=1 and install optional edge-tts to generate an mp3.
[13] quality -> quality (start) task=5
    quality started task 5
[14] quality -> manager (result) task=5
    Quality verdict: pass
    Score: 100
    Retry assignee: none
    Issues:
    - none
    
    Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
[15] manager -> human (result) task=1
    Manager review
    Goal: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    The selected bots finished and Quality reviewed the work before delivery.
    
    Subtask 2 [research] status=done
    Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original articles.
    3. Niche how-to channels in a narrow topic with recurring search interest.
    
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Exa

--- Subtasks ---
#2 assignee=research status=done
#3 assignee=business status=done
#4 assignee=content status=done
#5 assignee=quality status=done

--- Manager summary ---
Manager review
Goal: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
The selected bots finished and Quality reviewed the work before delivery.

Subtask 2 [research] status=done
Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
- Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
- Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
- Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
1. Explainers built from public tutorials and news.
2. Trend roundups that cite the original articles.
3. Niche how-to channels in a narrow topic with recurring search interest.

Citations:
[1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
[2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
[3] Example trend: news roundups — https://news.google.com/

Subtask 3 [business] status=done
Business strategy for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Idea 1: a cited explainer channel or newsletter in the researched niche.
Idea 2: a small digital product that packages the same research into checklists.
Idea 3: a service that turns public sources into weekly briefs for a narrow audience.
Recommended offer: start with one free brief, then a paid checklist only after demand is checked.
Audience: beginners who want a narrow topic explained with sources.
First 7 days: pick one niche, publish 3 draft outlines, and record questions from public comments.
Risks: weak demand, platform policy changes, and unsupported income claims.
No revenue is guaranteed.

Subtask 4 [content] status=done
Content draft pack for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Status: draft, not published.
Hook: Most faceless channels fail because they copy trends without checking sources.
Titles:
- 3 faceless YouTube formats worth testing
- A source-checked niche brief
YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
Shorts script: 30 seconds, one claim, one citation, one next step.
Thumbnail concepts: large title text, one simple icon, no fake income numbers.
Instagram caption: Draft notes from this week's research. Sources in the comments.
TikTok caption: One niche, one source, no hype.
These are drafts for the owner to edit.

Draft file: /tmp/aico-p2/content-offline/task-4.md
Voiceover skipped. Set AICO_TTS=1 and install optional edge-tts to generate an mp3.

Subtask 5 [quality] status=done
Quality verdict: pass
Score: 100
Retry assignee: none
Issues:
- none

Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
=== END DEMO ===
```

### Live search, mock summary

Command:

```bash
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=1 python -m aico demo "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"
```

```
=== ZYBER TEAM DEMO ===
Goal task #1: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Provider path recorded in logs. Status: done

--- Message log ---
[1] human -> manager (goal) task=1
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[2] manager -> manager (start) task=1
    manager started task 1
[3] manager -> research (assign) task=2
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[4] manager -> business (assign) task=3
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[5] manager -> content (assign) task=4
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[6] manager -> quality (assign) task=5
    Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
[7] research -> research (start) task=2
    research started task 2
[8] research -> manager (result) task=2
    Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    - How Much do YouTubers Make in 2027? + YouTube Earnings Calculator - Influencer Marketing Hub: How Much do YouTubers Make in 2027? + YouTube Earnings Calculator Influencer Marketing Hub [1]
    - Faceless YouTube Channel Guide - Metricool: Faceless YouTube Channel Guide Metricool [2]
    - Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) - AWISEE: Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) AWISEE [3]
    - Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch - Techpoint Africa: Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch Techpoint Africa [4]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original articles.
    3. Niche how-to channels in a narrow topic with recurring search interest.
    
    Citations:
    [1] How Much do YouTubers Make in 2027? + YouTube Earnings Calculator - Influencer Marketing Hub — https://news.google.com/rss/articles
[9] business -> business (start) task=3
    business started task 3
[10] business -> manager (result) task=3
    Business strategy for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    Idea 1: a cited explainer channel or newsletter in the researched niche.
    Idea 2: a small digital product that packages the same research into checklists.
    Idea 3: a service that turns public sources into weekly briefs for a narrow audience.
    Recommended offer: start with one free brief, then a paid checklist only after demand is checked.
    Audience: beginners who want a narrow topic explained with sources.
    First 7 days: pick one niche, publish 3 draft outlines, and record questions from public comments.
    Risks: weak demand, platform policy changes, and unsupported income claims.
    No revenue is guaranteed.
[11] content -> content (start) task=4
    content started task 4
[12] content -> manager (result) task=4
    Content draft pack for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    Status: draft, not published.
    Hook: Most faceless channels fail because they copy trends without checking sources.
    Titles:
    - 3 faceless YouTube formats worth testing
    - A source-checked niche brief
    YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
    Shorts script: 30 seconds, one claim, one citation, one next step.
    Thumbnail concepts: large title text, one simple icon, no fake income numbers.
    Instagram caption: Draft notes from this week's research. Sources in the comments.
    TikTok caption: One niche, one source, no hype.
    These are drafts for the owner to edit.
    
    Draft file: /tmp/aico-p2/content-live/task-4.md
    Voiceover skipped. Set AICO_TTS=1 and install optional edge-tts to generate an mp3.
[13] quality -> quality (start) task=5
    quality started task 5
[14] quality -> manager (result) task=5
    Quality verdict: pass
    Score: 100
    Retry assignee: none
    Issues:
    - none
    
    Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
[15] manager -> human (result) task=1
    Manager review
    Goal: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    The selected bots finished and Quality reviewed the work before delivery.
    
    Subtask 2 [research] status=done
    Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
    - How Much do YouTubers Make in 2027? + YouTube Earnings Calculator - Influencer Marketing Hub: How Much do YouTubers Make in 2027? + YouTube Earnings Calculator Influencer Marketing Hub [1]
    - Faceless YouTube Channel Guide - Metricool: Faceless YouTube Channel Guide Metricool [2]
    - Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) - AWISEE: Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) AWISEE [3]
    - Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch - Techpoint Africa: Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch Techpoint Africa [4]
    Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
    1. Explainers built from public tutorials and news.
    2. Trend roundups that cite the original art

--- Subtasks ---
#2 assignee=research status=done
#3 assignee=business status=done
#4 assignee=content status=done
#5 assignee=quality status=done

--- Manager summary ---
Manager review
Goal: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
The selected bots finished and Quality reviewed the work before delivery.

Subtask 2 [research] status=done
Research summary for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
- How Much do YouTubers Make in 2027? + YouTube Earnings Calculator - Influencer Marketing Hub: How Much do YouTubers Make in 2027? + YouTube Earnings Calculator Influencer Marketing Hub [1]
- Faceless YouTube Channel Guide - Metricool: Faceless YouTube Channel Guide Metricool [2]
- Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) - AWISEE: Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) AWISEE [3]
- Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch - Techpoint Africa: Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch Techpoint Africa [4]
Candidate faceless formats suggested by the retrieved titles and snippets (verify demand before producing videos):
1. Explainers built from public tutorials and news.
2. Trend roundups that cite the original articles.
3. Niche how-to channels in a narrow topic with recurring search interest.

Citations:
[1] How Much do YouTubers Make in 2027? + YouTube Earnings Calculator - Influencer Marketing Hub — https://news.google.com/rss/articles/CBMib0FVX3lxTE1NZ1NSVUhrVmxqdVBNYzUyWkliUUVtY1puRnZCZzhoMW1yWDQzcEdiS19ESDhOcXpUaXFQQ3ExakJyVEdfQzh5LU9LRmkxSlVURDFjWTJvMTNIU3B1aHdqdVQxdGpaTHlFbTRTYU5EOA?oc=5
[2] Faceless YouTube Channel Guide - Metricool — https://news.google.com/rss/articles/CBMiW0FVX3lxTE5pN0ZGc08tRkdPU0xZNlliTUhCcG91UW1ZbkttanJMRWNsZ2hsc0x0bTk3T0hmcTh1OEJMZENnVW1kWjZ6NjBaUjRXcmlBRVBOX2NQUUNGTkpfd0U?oc=5
[3] Top 10 Faceless YouTube Channels in 2026 (Live Stats + Tips) - AWISEE — https://news.google.com/rss/articles/CBMibkFVX3lxTE9FWFFGSjd0WVdIT1lPeWZVTGFQWldMcUlNaDFPZUxJeHI0blVHcEFsdGJmZ1N5WkphS0pqblhkVGl1NWJmdHJBSWNYMjh2YVo5Zl8wbEtZU2NkdTFEUnFjVnJYd0hVMm5ockRWQmpn?oc=5
[4] Top 25 trending YouTube topics in Q1 & Q2 2025 you should watch - Techpoint Africa — https://news.google.com/rss/articles/CBMia0FVX3lxTE9kcTRJelpMZG5JOE9xT1dtR0NfZG9RcmhHcXFoY2dGbEFzMWVPaGxhZEFxY3pmclVfNFZ6MEpGU0dfa0NPRFRIVmVFaGxDR2tmNDZrNEMwd2c2UHRYc1JpSXY1Q3Y0NUdqZHQ4?oc=5

Subtask 3 [business] status=done
Business strategy for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Idea 1: a cited explainer channel or newsletter in the researched niche.
Idea 2: a small digital product that packages the same research into checklists.
Idea 3: a service that turns public sources into weekly briefs for a narrow audience.
Recommended offer: start with one free brief, then a paid checklist only after demand is checked.
Audience: beginners who want a narrow topic explained with sources.
First 7 days: pick one niche, publish 3 draft outlines, and record questions from public comments.
Risks: weak demand, platform policy changes, and unsupported income claims.
No revenue is guaranteed.

Subtask 4 [content] status=done
Content draft pack for: Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script
Status: draft, not published.
Hook: Most faceless channels fail because they copy trends without checking sources.
Titles:
- 3 faceless YouTube formats worth testing
- A source-checked niche brief
YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
Shorts script: 30 seconds, one claim, one citation, one next step.
Thumbnail concepts: large title text, one simple icon, no fake income numbers.
Instagram caption: Draft notes from this week's research. Sources in the comments.
TikTok caption: One niche, one source, no hype.
These are drafts for the owner to edit.

Draft file: /tmp/aico-p2/content-live/task-4.md
Voiceover skipped. Set AICO_TTS=1 and install optional edge-tts to generate an mp3.

Subtask 5 [quality] status=done
Quality verdict: pass
Score: 100
Retry assignee: none
Issues:
- none

Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
=== END DEMO ===
```

### Optional voiceover

`edge-tts` was installed only for this check. The Content bot wrote an mp3 when `AICO_TTS=1`.

```
=== ZYBER TEAM DEMO ===
Goal task #1: Draft a Shorts script for a faceless explainer
Provider path recorded in logs. Status: done

--- Message log ---
[1] human -> manager (goal) task=1
    Draft a Shorts script for a faceless explainer
[2] manager -> manager (start) task=1
    manager started task 1
[3] manager -> research (assign) task=2
    Draft a Shorts script for a faceless explainer
[4] manager -> content (assign) task=3
    Draft a Shorts script for a faceless explainer
[5] manager -> quality (assign) task=4
    Draft a Shorts script for a faceless explainer
[6] research -> research (start) task=2
    research started task 2
[7] research -> manager (result) task=2
    Research summary for: Draft a Shorts script for a faceless explainer
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
    [3] Example trend: news roundups — https://news.google.com/
[8] content -> content (start) task=3
    content started task 3
[9] content -> manager (result) task=3
    Content draft pack for: Draft a Shorts script for a faceless explainer
    Status: draft, not published.
    Hook: Most faceless channels fail because they copy trends without checking sources.
    Titles:
    - 3 faceless YouTube formats worth testing
    - A source-checked niche brief
    YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
    Shorts script: 30 seconds, one claim, one citation, one next step.
    Thumbnail concepts: large title text, one simple icon, no fake income numbers.
    Instagram caption: Draft notes from this week's research. Sources in the comments.
    TikTok caption: One niche, one source, no hype.
    These are drafts for the owner to edit.
    
    Draft file: /tmp/aico-p2/content-tts/task-3.md
    Voiceover file: /tmp/aico-p2/content-tts/task-3.mp3
[10] quality -> quality (start) task=4
    quality started task 4
[11] quality -> manager (result) task=4
    Quality verdict: pass
    Score: 100
    Retry assignee: none
    Issues:
    - none
    
    Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
[12] manager -> human (result) task=1
    Manager review
    Goal: Draft a Shorts script for a faceless explainer
    The selected bots finished and Quality reviewed the work before delivery.
    
    Subtask 2 [research] status=done
    Research summary for: Draft a Shorts script for a faceless explainer
    - Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
    - Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
    - Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
    Citations:
    [1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
    [2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
    [3] Example trend: news roundups — https://news.google.com/
    
    Subtask 3 [content] status=done
    Content draft pack for: Draft a Shorts script for a faceless explainer
    Status: draft, not published.
    Hook: Most faceless channels fail because they copy trends without checking sources.
    Titles:
    - 3 faceless Yo

--- Subtasks ---
#2 assignee=research status=done
#3 assignee=content status=done
#4 assignee=quality status=done

--- Manager summary ---
Manager review
Goal: Draft a Shorts script for a faceless explainer
The selected bots finished and Quality reviewed the work before delivery.

Subtask 2 [research] status=done
Research summary for: Draft a Shorts script for a faceless explainer
- Faceless YouTube channel formats: YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter. [1]
- Example trend: explainers and tutorials: Tutorial content is a common faceless format: screen recordings, narration, and cited sources. [2]
- Example trend: news roundups: News roundup channels summarize public reporting and link back to original articles. [3]
Citations:
[1] Faceless YouTube channel formats — https://en.wikipedia.org/wiki/YouTube
[2] Example trend: explainers and tutorials — https://en.wikipedia.org/wiki/Tutorial
[3] Example trend: news roundups — https://news.google.com/

Subtask 3 [content] status=done
Content draft pack for: Draft a Shorts script for a faceless explainer
Status: draft, not published.
Hook: Most faceless channels fail because they copy trends without checking sources.
Titles:
- 3 faceless YouTube formats worth testing
- A source-checked niche brief
YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.
Shorts script: 30 seconds, one claim, one citation, one next step.
Thumbnail concepts: large title text, one simple icon, no fake income numbers.
Instagram caption: Draft notes from this week's research. Sources in the comments.
TikTok caption: One niche, one source, no hype.
These are drafts for the owner to edit.

Draft file: /tmp/aico-p2/content-tts/task-3.md
Voiceover file: /tmp/aico-p2/content-tts/task-3.mp3

Subtask 4 [quality] status=done
Quality verdict: pass
Score: 100
Retry assignee: none
Issues:
- none

Quality notes: deterministic verdict is pass. Checked accuracy, citations, banned claims, and completeness.
=== END DEMO ===
```
