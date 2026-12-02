# Nitro Arcade — Vercel deployment

This folder is the GitHub repository root. Its `index.html` is the website and
`api/index.py` is a Vercel Python Function. Scores and the leaderboard use the
existing Google Sheet through your deployed Apps Script bridge. No SQLite file
is needed on Vercel.

## Deploy

1. Rotate the Apps Script property `NITRO_BRIDGE_KEY` because the previous value
   was shared in chat. Keep the new value private.
2. Create a GitHub repository and upload the contents of this folder (not the
   folder itself, unless you set Vercel's Root Directory accordingly).
3. In Vercel choose **Add New → Project**, import the GitHub repository, and
   deploy. Use the default Other framework preset; there is no build command.
4. In Vercel **Project Settings → Environment Variables**, add:
   - `NITRO_SHEET_BRIDGE_KEY`: the new Apps Script property value
   - `NITRO_SESSION_KEY`: a separate, long random string for signed player cookies
   - `NITRO_SHEET_WEB_APP_URL`: your Apps Script `/exec` URL (already included as a
     non-secret default in `api/index.py`, so this variable is optional)
5. Redeploy after adding environment variables. Check `/api/status`; it should
   return `{"sheet":true,"ready":true}`. Play a round, confirm the new row in
   the Sheet's `Scores` tab, then confirm the leaderboard shows it after sharing.

Do not commit `.env` files, credentials, or local `data/` files. `.gitignore`
excludes them.

## Important limits before a public prize campaign

This is a playable campaign prototype. Scores originate in the browser and can
be forged by a technical visitor. The "I've posted" action is also self
reported. Add server-verified gameplay, rate limits, moderation, and verified
identity/share checks before awarding prizes. The current Google Sheet stores
player alias, company, avatar, game, score, time, and share flag; it does not
store passwords, LinkedIn credentials, or email addresses.
