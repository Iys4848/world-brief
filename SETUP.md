# Setup checklist

Everything here is free with your Claude Pro plan. Never paste a password, token
or key into the Claude chat: secrets go into GitHub with `gh secret set NAME --repo
Iys4848/world-brief`, run in your own PowerShell window (typing is hidden).

## Done

- GitHub repository, Git and the GitHub CLI
- Instagram professional account @snip.oftheday in the "Iys" business portfolio
- Facebook account and the Snip of the Day Page (not needed by the current setup)

## 1. Phone alerts (3 min)

1. Install **ntfy** from the Play Store.
2. Subscribe to the private topic Claude gave you in the chat (server ntfy.sh).
3. Android Settings → Apps → ntfy → Battery → **Unrestricted**.

## 2. Claude scheduled task (Claude sets this up with you)

The research runs as a scheduled task on your Claude Pro plan. It needs the Claude
GitHub app to have access to `Iys4848/world-brief` so it can push editions.

## 3. Instagram connection (after Meta lifts the new-device hold)

Meta's developer site currently says "You can't make this change at the moment" for
the new Facebook account. Use Facebook normally for a day or two, then:

1. Finish the developer sign-up at developers.facebook.com (email code).
2. Claude creates an app with **Instagram API → API setup with Instagram login**.
3. You click **Add account / Generate token**, sign in as @snip.oftheday in the
   pop-up, copy the token, and run:
   ```
   gh secret set IG_ACCESS_TOKEN --repo Iys4848/world-brief
   ```
4. Create a GitHub token that can save the renewed Instagram token:
   github.com → Settings → Developer settings → Fine-grained tokens → Generate:
   repository access **Only world-brief**, permission **Secrets: Read and write**,
   expiry up to 1 year. Then:
   ```
   gh secret set SECRETS_PAT --repo Iys4848/world-brief
   ```
5. Claude runs Tools → `check`, then one test post, then sets `BRIEF_LIVE` to `true`.
