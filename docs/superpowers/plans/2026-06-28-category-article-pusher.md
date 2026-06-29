# Category Article Pusher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a pipeline skill that pushes COS-rewritten category content and outer-link articles to the Shanghuiyi article API.

**Architecture:** Create a `category-article-pusher` skill with a deterministic per-category Python script. The main agent reads `cos_upload_manifest.json`, dispatches one category subagent per manifest entry with max concurrency 4, and merges per-category summaries into `article_push_manifest.json`.

**Tech Stack:** Codex skill markdown, Python 3, `requests`, `unittest`, JSON files.

---

### Task 1: Script Behavior

**Files:**
- Create: `category-article-pusher/scripts/push_category_articles.py`
- Create: `category-article-pusher/tests/test_push_category_articles.py`

- [ ] **Step 1: Write failing tests**

Test payload construction for content records, outer-link records, and summary generation with a mocked HTTP post function.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m unittest category-article-pusher.tests.test_push_category_articles`

- [ ] **Step 3: Implement script**

Implement CLI inputs for `--content-json`, `--outer-link-json`, `--category-ids`, `--app-key`, `--summary-json`, `--api-url`, `--delay`, `--start`, and `--count`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m unittest category-article-pusher.tests.test_push_category_articles`

### Task 2: Skill Contract

**Files:**
- Create: `category-article-pusher/SKILL.md`
- Create: `category-article-pusher/agents/openai.yaml`

- [ ] **Step 1: Write skill instructions**

Document required inputs, APP_KEY behavior, per-category subagent prompt, script command, output contract, error handling, and validation.

- [ ] **Step 2: Validate skill metadata**

Run: `python C:\Users\niesh\.codex\skills\.system\skill-creator\scripts\quick_validate.py category-article-pusher`

### Task 3: Pipeline Hook

**Files:**
- Modify: `category-to-list-pipeline/SKILL.md`

- [ ] **Step 1: Add pusher stage**

Mention `category-article-pusher` after `category-content-cos-uploader`, including APP_KEY reuse and max concurrency 4.

- [ ] **Step 2: Verify no online push during validation**

Run local tests and skill validation only; do not call the production API.
