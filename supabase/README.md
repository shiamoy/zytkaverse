# ZYTKAVERSE community login setup

This repository now contains the first database migration for community accounts, per-code feedback, and comments.

## Authentication plan

- Google sign-in: Supabase Auth Google provider.
- Phone OTP: Supabase Auth phone provider. SMS requires a paid messaging provider.
- WhatsApp OTP: supported through Twilio / Twilio Verify; delivery charges apply.
- Steam: separate custom OpenID integration is required. It is not one of Supabase's built-in social providers, so it is intentionally not enabled by this database-only setup.
- NetEase: excluded from the plan.

The intended account model is one ZYTKAVERSE profile per Supabase user. Additional sign-in methods should be linked to the same user identity where the provider supports secure identity linking. Do not automatically merge accounts based only on matching email/phone strings.

## Create the backend

1. Create a Supabase project at https://supabase.com/dashboard.
2. Open SQL Editor and run `schema.sql` from this folder.
3. In Authentication > URL Configuration, set the site URL to `https://zytkaverse.pages.dev` and add the same domain plus local development URLs to the redirect allow-list.
4. In Authentication > Providers, enable Google and configure its OAuth client credentials.
5. Enable Phone only after configuring an SMS provider. For WhatsApp OTP, use Twilio / Twilio Verify and check its current delivery pricing before enabling it.
6. Copy the Project URL and publishable key for the website integration. Never put a service-role key in browser code.

## Database tables

- `profiles`: public username/display name/avatar for each account.
- `code_feedback`: one status per user, game, and redeem code (`working`, `not_working`, `expired`, `already_redeemed`).
- `comments`: visitor comments attached to a game and code.

Row Level Security is enabled. Visitors can read public profiles, feedback totals/data, and visible comments. Only authenticated users can submit feedback/comments, and users can edit only their own records.

## Important deployment note

The live site is still a static Cloudflare Pages site. Creating this schema does not turn login or comments on by itself. The frontend integration, Google provider credentials, phone provider credentials, and Steam OpenID service still need to be configured before these features can be used.
