# ✉️ TranscriptAI — Professional HTML Email System

> Automated branded sales email generation from call transcriptions.

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [How It Works — End-to-End Flow](#how-it-works)
3. [Email Types](#email-types)
4. [Architecture & File Structure](#architecture--file-structure)
5. [Required Configuration](#required-configuration)
6. [Template System](#template-system)
7. [API Reference](#api-reference)
8. [Frontend Integration](#frontend-integration)
9. [Customisation Guide](#customisation-guide)
10. [Troubleshooting](#troubleshooting)

---

## Overview

TranscriptAI's email system automatically generates **professional, branded HTML emails** from sales call transcriptions. After a call is processed and analysed by the AI pipeline, the sales rep can click **"Generate Email"** on any follow-up card to instantly produce a fully-styled email ready to send.

### What You Get

| Feature | Detail |
|---|---|
| **Branded template** | Blue Chip Informatics logo + corporate banner |
| **Personalised body** | GPT-4o-mini writes the body based on the actual call |
| **Two email types** | Follow-up (action-driven) or General (thank-you) |
| **HTML Preview** | Live rendered preview inside the app |
| **Plain Text view** | Tab-switchable fallback |
| **Copy HTML** | Paste directly into Gmail, Outlook, etc. |
| **Copy Text** | Plain text for simple mailers |
| **Signature block** | Caller name auto-filled from transcript extraction |
| **CTA Button** | "Schedule a Call" or "Get in Touch" |

---

## How It Works

```
Call Audio File
      │
      ▼
┌─────────────────────┐
│  Transcription AI   │  Faster-Whisper → full text
└─────────────────────┘
      │
      ▼
┌─────────────────────┐
│  Sales Intelligence │  Extracts:
│     Agent (LLM)     │  • caller_name   (sales rep)
│                     │  • receiver_name (customer contact)
│                     │  • customer_company
│                     │  • pain_points, objections
│                     │  • next_action, lead_stage
└─────────────────────┘
      │
      ▼
┌─────────────────────┐
│  Stored in SQLite   │  All fields saved with the transcription
└─────────────────────┘
      │
      ▼  (User clicks "Generate Email")
┌─────────────────────┐
│  POST /api/         │  Frontend sends call metadata to API
│  generate-email     │
└─────────────────────┘
      │
      ├──► has next_action? → FOLLOW-UP prompt
      └──► no next_action?  → GENERAL / THANK-YOU prompt
      │
      ▼
┌─────────────────────┐
│   GPT-4o-mini       │  Writes personalised plain-text
│   (LLM)             │  email body (under 120 words)
└─────────────────────┘
      │
      ▼
┌─────────────────────┐
│  email_template.py  │  Wraps text in branded HTML:
│  build_html_email() │  • Logo header (blue gradient)
│                     │  • Business banner image
│                     │  • Styled paragraphs
│                     │  • CTA button
│                     │  • Signature block
│                     │  • Footer
└─────────────────────┘
      │
      ▼
┌─────────────────────┐
│  API Response       │  Returns:
│                     │  • email_html  (full HTML string)
│                     │  • email       (plain text)
└─────────────────────┘
      │
      ▼
┌─────────────────────┐
│  Browser Modal      │  Renders HTML inside <iframe>
│  (sandboxed iframe) │  Tabs: HTML Preview / Plain Text
└─────────────────────┘
```

---

## Email Types

### 1. Follow-up Email (`needs_followup = True`)

**Triggered when:** The call has a `next_action` and the lead stage is not `T4 Won` / `T4 Loss`.

**Content includes:**
- Reference to the specific call discussion
- Customer pain points addressed
- Clear call-to-action based on the next step
- CTA Button: **"Schedule a Call"**

**Example next_action → email behaviour:**
| Next Action | Email Focus |
|---|---|
| "Schedule demo next week" | Demo scheduling CTA |
| "Send product brochure" | Info delivery follow-up |
| "Call back after 3:30 PM" | Callback reminder |
| "Connect with decision-maker" | Escalation approach |

---

### 2. General / Thank-You Email (`needs_followup = False`)

**Triggered when:** No `next_action` exists, or stage is `T4 Won` / `T4 Loss`.

**Content includes:**
- Thank-you for the call
- Brief reference to topics discussed (from summary)
- No sales pressure
- CTA Button: **"Get in Touch"**

**Used for:**
- Pre-recorded calls (monologue, no two-way conversation detected)
- Completed deals (won/lost)
- Short informational calls

---

## Architecture & File Structure

```
TranscriptAI/
├── app/
│   ├── email_template.py          ← HTML email builder (NEW)
│   ├── static/
│   │   ├── images/
│   │   │   ├── bci_logo_small.png ← Blue Chip logo (1KB, optimised)
│   │   │   ├── email_banner.jpg   ← Corporate banner (24KB, optimised)
│   │   │   ├── bci_logo.png       ← Full-size original
│   │   │   └── email_banner.png   ← Full-size original
│   │   ├── css/style.css          ← Modal, iframe, tab button styles
│   │   └── js/app.js              ← generateEmail(), switchEmailTab(),
│   │                                 copyEmailHTML(), copyEmailText()
│   ├── api/routes.py              ← POST /api/generate-email endpoint
│   ├── agents/
│   │   └── sales_intelligence_agent.py  ← Extracts caller_name, receiver_name etc.
│   ├── db/database.py             ← Stores and queries all CRM fields
│   └── templates/index.html       ← Email modal HTML structure
└── docs/
    └── EMAIL_SYSTEM.md            ← This file
```

---

## Required Configuration

### 1. LLM API Key (Required for email body generation)

The email body text is generated by GPT-4o-mini. You need an OpenAI API key.

**Set in your `.env` or `config/settings.py`:**

```env
OPENAI_API_KEY=sk-...your-key-here...
```

**Fallback chain:**
```
1. GGUF Local Model (if loaded)  →  fastest, fully offline
2. GPT-4o-mini (OpenAI)         →  recommended, best quality
3. Error message returned        →  if neither available
```

> **Note:** The local GGUF model can generate emails but quality may be lower.
> GPT-4o-mini is recommended for professional sales emails.

---

### 2. Static Images (Required for branding)

These files must exist at these exact paths:

| File | Purpose | Size |
|---|---|---|
| `app/static/images/bci_logo_small.png` | Header logo | ~1KB (200×60px) |
| `app/static/images/email_banner.jpg` | Banner image | ~24KB (600×200px) |

**If images are missing:** The template gracefully falls back — logo area shows "Blue Chip Informatics" as text, banner section is hidden.

**To update the logo:** Replace `bci_logo_small.png` with your new logo resized to approximately 200×60 pixels.

**To update the banner:** Replace `email_banner.jpg` with any JPEG image at 600×200px.

---

### 3. Upstream: Sales Intelligence Agent Output

The email system depends on these fields being extracted from the call:

| Field | Source | Used For |
|---|---|---|
| `caller_name` | SalesIntelligenceAgent | Email signature (sender name) |
| `receiver_name` | SalesIntelligenceAgent | Email greeting ("Hi Lou,") |
| `customer_company` | SalesIntelligenceAgent | Context in email body |
| `next_action` | SalesIntelligenceAgent | Determines email type + CTA |
| `lead_stage` | SalesIntelligenceAgent | Determines email type |
| `pain_points` | SalesIntelligenceAgent | Referenced in follow-up body |
| `objections` | SalesIntelligenceAgent | Addressed in follow-up body |
| `summary` | SummaryAgent | Main context for LLM prompt |

> **If any field is empty:** The system handles it gracefully — no hallucination.
> Empty fields are simply omitted from the prompt context.

---

## Template System

### `app/email_template.py`

The core of the email system. All rendering happens here.

#### Key Function

```python
build_html_email(
    body_text: str,          # LLM-generated plain text body
    recipient_name: str,     # Customer contact name
    customer_company: str,   # Customer company name
    caller_name: str,        # Sales rep name (for signature)
    is_followup: bool,       # True = follow-up, False = general
    cta_text: str,           # Optional: override CTA button text
    cta_url: str,            # Optional: override CTA link
) -> str                     # Returns complete HTML email string
```

#### How Images Are Embedded

Images are read from disk and converted to **Base64 data URIs** so the email is completely **self-contained** — no external image hosting required.

```python
data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEA...
```

This means:
- ✅ Works offline / in any email client
- ✅ No broken image links
- ✅ No external server needed
- ⚠️ Increases email HTML size by ~33% (images are ~41KB total)

#### Template Structure

```
┌─────────────────────────────────┐
│  BLUE GRADIENT HEADER           │
│  [Logo]           Follow-up     │
├─────────────────────────────────┤
│  BANNER IMAGE                   │
│  (Business professionals photo) │
├─────────────────────────────────┤
│  EMAIL BODY                     │
│  Hi [Receiver Name],            │
│                                 │
│  [LLM-generated paragraphs]     │
│                                 │
├─────────────────────────────────┤
│        [CTA BUTTON]             │
│    "Schedule a Call"            │
├─────────────────────────────────┤
│  ────────────────────────────── │
│  Warm regards,                  │
│  [Caller Name]                  │
│  Sales Representative           │
│  Blue Chip Informatics Pvt. Ltd │
├─────────────────────────────────┤
│  FOOTER                         │
│  © 2026 Blue Chip Informatics   │
│  Generated by TranscriptAI      │
└─────────────────────────────────┘
```

---

## API Reference

### `POST /api/generate-email`

Generates a professional branded HTML email from call metadata.

**Request Body:**

```json
{
  "customer_company": "Sturgeon Electric",
  "receiver_name": "Lou",
  "caller_name": "Ashton",
  "pain_points": ["Issues with existing ERP", "Manual reporting"],
  "objections": ["Budget constraints"],
  "next_action": "Schedule a demo next week",
  "summary": "Called Lou at Sturgeon Electric. Discussed ERP pain points...",
  "lead_stage": "T1"
}
```

**Response:**

```json
{
  "email": "Hi Lou,\n\nThank you for taking the time...\n\nBest regards,",
  "email_html": "<!DOCTYPE html><html>...(full HTML string)...</html>"
}
```

**Email type determination logic:**
```python
has_followup = (
    next_action is not None
    and next_action.strip() != ""
    and lead_stage not in ("T4 Won", "T4 Loss")
)
```

---

## Frontend Integration

### Modal Structure (`index.html`)

```html
<div class="email-modal email-modal-wide">
    <!-- Header with tab switcher -->
    <div class="email-modal-header">
        <h3>✉️ Professional Email Preview</h3>
        <div class="email-view-tabs">
            <button onclick="switchEmailTab('html')">HTML Preview</button>
            <button onclick="switchEmailTab('text')">Plain Text</button>
        </div>
    </div>

    <!-- Body: iframe for HTML, pre for text -->
    <div class="email-modal-body">
        <div id="email-html-view">
            <iframe id="email-iframe" sandbox="allow-same-origin"></iframe>
        </div>
        <pre id="email-content" style="display:none;"></pre>
    </div>

    <!-- Footer: action buttons -->
    <div class="email-modal-footer">
        <button onclick="copyEmailHTML()">Copy HTML</button>
        <button onclick="copyEmailText()">Copy Text</button>
        <button onclick="close">Close</button>
    </div>
</div>
```

### Key JavaScript Functions (`app.js`)

| Function | Purpose |
|---|---|
| `generateEmail(idx)` | Fetches email from API, renders HTML in iframe |
| `switchEmailTab('html'\|'text')` | Toggles between HTML preview and plain text |
| `copyEmailHTML()` | Copies full HTML source to clipboard |
| `copyEmailText()` | Copies plain text body to clipboard |
| `closeEmailModal(e)` | Closes modal on overlay click |

### Global State Variables

```javascript
let _currentEmailHTML = '';  // Full HTML string from API
let _currentEmailText = '';  // Plain text body from API
```

---

## Customisation Guide

### Change the Logo

1. Prepare your logo image at **200×60px** (PNG with transparent background recommended)
2. Save it as `app/static/images/bci_logo_small.png`
3. Restart the server — it will be embedded on next email generation

### Change the Banner Image

1. Prepare your banner at **600×200px** as a JPEG
2. Save it as `app/static/images/email_banner.jpg`
3. No server restart needed (loaded at request time)

### Change Company Name in Footer

Edit `app/email_template.py`:

```python
# Find this line in the SIGNATURE section:
<span>Blue Chip Informatics Pvt. Ltd.</span>

# And in the FOOTER section:
&copy; {year} Blue Chip Informatics Private Limited.
```

### Change the Header Gradient Colour

Edit `app/email_template.py`:

```python
# Find the HEADER section:
style="background: linear-gradient(135deg, #0077b6 0%, #00a8e8 100%)"
#                                          ^^^^^^^^         ^^^^^^^^
#                                          dark blue        light blue — change these
```

### Change CTA Button Text

Pass `cta_text` to `build_html_email()` in `routes.py`:

```python
email_html = build_html_email(
    ...,
    cta_text="Book a Demo",     # Override default text
    cta_url="https://calendly.com/your-link",  # Add actual booking link
)
```

### Add a Booking Link to the CTA Button

In `app/api/routes.py`, update the `build_html_email()` call:

```python
email_html = build_html_email(
    ...,
    cta_url="https://calendly.com/bluechip-informatics",
)
```

---

## Troubleshooting

### Email body says "Email generation unavailable"

**Cause:** No LLM is configured.

**Fix:** Add your OpenAI API key to the environment:
```env
OPENAI_API_KEY=sk-...
```
Or ensure the local GGUF model is loaded properly.

---

### Logo or banner not showing in email

**Cause:** Image files missing from `app/static/images/`.

**Check:**
```
app/static/images/bci_logo_small.png  ← must exist
app/static/images/email_banner.jpg    ← must exist
```

**Fix:** Re-run image generation or copy your own files to those paths.

---

### Email body contains `[Your Name]` placeholders

**Cause:** LLM temperature was too high or prompt guard failed.

**Fix:** Already mitigated in the prompt:
```
- End with only "Best regards," — do NOT add any name, position, company, 
  or contact info placeholders. No brackets like [Your Name] etc.
```
If it still appears, lower the temperature in `routes.py`:
```python
temperature=0.1  # Already set to 0.2, lower if needed
```

---

### HTML email looks broken when pasted into Gmail

**Cause:** Gmail strips certain CSS properties.

**This is expected behaviour.** The template already uses:
- ✅ Table-based layout (not `flexbox` / `grid`)
- ✅ Inline `style=""` attributes on every element
- ✅ No external CSS files referenced
- ✅ No JavaScript

If specific elements break, check Gmail's [supported CSS list](https://developers.google.com/gmail/design/reference/supported_css).

---

### `email_html` is missing from API response

**Cause:** Import error in `email_template.py`.

**Check:**
```bash
.venv\Scripts\python -c "from app.email_template import build_html_email; print('OK')"
```

---

## Lead Stage Reference

| Stage | Meaning | Email Type |
|---|---|---|
| Suspect | Not yet contacted | Follow-up |
| T0 | First call, no confirmed need | Follow-up |
| T1 | Need confirmed, follow-up requested | Follow-up |
| T2 | Demo scheduling | Follow-up |
| T3 | Post-demo, commercial negotiation | Follow-up |
| T4 Won | Deal closed | General (thank-you) |
| T4 Loss | Deal lost | General (acknowledgement) |

---

*Generated by TranscriptAI Sales Assistant · Blue Chip Informatics Pvt. Ltd.*
