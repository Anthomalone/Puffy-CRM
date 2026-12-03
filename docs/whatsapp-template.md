# WhatsApp template for the sales alert (to submit in the 360dialog hub)

WhatsApp only lets a business start a conversation with a template that Meta has approved. Submit this one before live sending (F16). Nothing is sent until then.

## The template

- **Name:** `hot_lead_alert` (lowercase letters and underscores, as Meta requires)
- **Language:** English (`en`)
- **Category:** Utility (see the note below)
- **Body:**

> Hot lead alert from Puffy Lead Desk: {{1}}, lead number {{2}}, scored {{3}} out of 10 from source {{4}}. Reasons: {{5}}. Please call them back on {{6}}. Note for the caller: {{7}}. This message was sent automatically by Puffy Lead Desk.

- **Sample values** (Meta asks for samples when you submit):
  1. Sage
  2. L-1001
  3. 10
  4. Google Ads
  5. Added a mattress to the cart +3; Chat: ready to buy +3; Google Ads +2
  6. +12125550142
  7. none

## How it follows Meta's rules (checked on 2026-12-03)

- It starts and ends with fixed words: "The message template cannot start or end with a parameter" (Meta, template review).
- The variables are numbered in order from 1 (Meta, template fundamentals), and the code sends the seven values in that order.
- No two variables sit next to each other (360dialog: "Avoid having 2 parameters next to each other").
- The body is well under Meta's 1,024-character limit; each value is one line, at most 200 characters, never empty (the code fills "-" or "none").
- Meta gives no exact ratio for "too many variables relative to the message length"; the fixed text was lengthened to keep a clear sentence around every variable.

## Note on the category

Meta defines Utility as non-promotional and specific to a user's request or account. It does not say how to classify alerts sent to your own staff. This alert is non-promotional and tied to one specific lead, so Utility is the best fit; if Meta re-categorises or rejects it (reason INCORRECT_CATEGORY), resubmit as the category it suggests. Review decisions take up to 24 hours.

## After approval (F16)

Put these in `.env.local` yourself (never in chat or in a file that is committed):
- `D360_API_KEY` = your 360dialog API key
- `D360_TEMPLATE_NAME` = `hot_lead_alert`
- `SALES_WHATSAPP_TO` = the receiving number(s), comma-separated (start with your own)
- `LEAD_ALERTS_LIVE` = `yes`, only when you have said "go"
