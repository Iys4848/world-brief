# Your setup checklist

Do these in order. Never paste a password, token or key into the Claude chat.
Secrets go into GitHub with `gh secret set NAME`, which you run in **your own**
PowerShell window: it asks for the value with the typing hidden.

Tell Claude when you finish each part; Claude handles everything in between.
After Part 1, add `--repo YOUR-GITHUB-NAME/world-brief` to each `gh secret set`
command below so it works from any folder (Claude will confirm the exact name).

---

## Part 1: GitHub (10 min)

1. Make a free account at https://github.com/signup if you don't have one.
2. Install Git and the GitHub CLI. In PowerShell:
   ```
   winget install --id Git.Git -e
   winget install --id GitHub.cli -e
   ```
   Close and reopen PowerShell afterwards.
3. Sign in (this opens your browser):
   ```
   gh auth login
   ```
   Choose: GitHub.com → HTTPS → Yes (authenticate Git) → Login with a web browser.

**Then tell Claude "GitHub done".** Claude creates a private repository called
`world-brief` and uploads the code.

---

## Part 2: Instagram and Facebook (15 min)

1. In the Instagram app on your trial account: Settings → Account type and tools →
   **Switch to professional account** → **Business**.
2. Create a Facebook Page for the account if you don't have one
   (facebook.com/pages/create), named like your Instagram page.
3. Link them: on the Facebook Page → Settings → Linked accounts → Instagram →
   Connect, and sign in to the trial account there.

---

## Part 3: Meta business and app (30–45 min, the slow part)

1. Go to https://business.facebook.com and create a **Business portfolio**.
2. In Business settings → Accounts → **Pages**: add your Page.
   Accounts → **Instagram accounts**: add the trial account.
3. Go to https://developers.facebook.com → My Apps → **Create app**.
   Use case: **Other** → App type: **Business** → connect it to your business portfolio.
4. In the app dashboard, add the **Instagram** product and choose
   **API setup with Facebook login**. Leave the app in Development mode; for your
   own account you don't need App Review.
5. Back in Business settings → Users → **System users** → Add → name `world-brief-bot`,
   role **Admin**.
6. On that system user → **Assign assets**:
   - Apps → your app → Full control
   - Pages → your Page → Full control
   - Instagram accounts → your trial account → Full control
7. On the system user → **Generate new token** → choose your app →
   Token expiration: **Never** → tick these permissions:
   `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`,
   `pages_show_list`, `pages_read_engagement`, `business_management`
   → Generate. Copy the token.
8. Immediately, in your own PowerShell, inside the `world-brief` folder:
   ```
   gh secret set IG_ACCESS_TOKEN
   ```
   Paste the token when asked, then press Enter. Close the Meta page.

---

## Part 4: Claude API (5 min)

1. https://platform.claude.com → sign in → **Billing**: add a payment method and
   buy starting credits (e.g. $20).
2. **Limits**: set a monthly spend limit (suggested $80).
3. **API keys** → Create key named `world-brief`. Copy it, then:
   ```
   gh secret set ANTHROPIC_API_KEY
   ```

---

## Part 5: Cloudflare R2 image storage (10 min)

Meta downloads each slide from a public web address, so the images need a home.

1. Sign up at https://dash.cloudflare.com. Open **R2 Object Storage**. Cloudflare asks
   for a payment method to turn on R2 even on the free tier; usage here stays far
   below the free 10 GB.
2. **Create bucket** named `world-brief-media`.
3. Bucket → Settings → **Public access** → R2.dev subdomain → **Allow**. Copy the
   public URL (looks like `https://pub-xxxx.r2.dev`).
4. Bucket → Settings → **Object lifecycle rules** → add a rule: delete objects 7 days
   after upload.
5. R2 overview → **Manage API tokens** → Create API token → permission
   **Object Read & Write**, applied to **world-brief-media** only → Create.
6. Store the values:
   ```
   gh secret set R2_ACCOUNT_ID
   gh secret set R2_ACCESS_KEY_ID
   gh secret set R2_SECRET_ACCESS_KEY
   gh secret set R2_BUCKET
   gh secret set R2_PUBLIC_BASE_URL
   ```
   (`R2_BUCKET` is `world-brief-media`. The account ID is on the R2 overview page.)

---

## Part 6: Phone alerts on the Moto Edge 70 (3 min)

1. Install **ntfy** from the Play Store.
2. Tap **+** and subscribe to the topic `wb-8547e010dca1a1ff81c08d47`
   (server: ntfy.sh). Keep that name private.
3. Android Settings → Apps → ntfy → Battery → **Unrestricted**, so alerts aren't delayed.
4. Optional: install the **GitHub** app and sign in, to pause posting or re-run a failed
   edition from your phone.

**Then tell Claude "accounts done".** Claude runs three dry runs (no posting) and
shows you the results, then one test post, then turns the schedule on.
