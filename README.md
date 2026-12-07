# StoryBot — roz 6 English story shorts, free, auto upload

Har run mein ye system khud:
1. **Kahani:** Google Gemini (official) nayi kahani likhta hai. Backup: GitHub Models (OpenAI GPT-4.1, GitHub ke andar free, koi key nahi), phir Groq (optional).
2. **Har cheez nayi:** kahani, characters ke naam aur shakal, jagah, zamana, tasveeron ka style, awaazein aur music har video mein naye. Pichli tamam kahaniyan `history.json` mein yaad rehti hain; dobara jaisi kahani ya naam aaye to bot use reject karke nayi likhwata hai.
3. **Series (Part 1, 2, 3...):** kuch kahaniyan 2–4 parts mein aati hain. Har part mein wahi characters, wahi shakal, wahi awaazein aur wahi jagah; har part cliffhanger par khatam, aakhri part mein moral. Series khatam hote hi agli kahani mein sab kuch naya.
4. **Tasveerein:** Cloudflare Workers AI – FLUX.2 [klein] (official, free 10,000 neurons/day, seedhi 9:16). Pehli tasveer ko reference bana kar baqi tasveeron mein character ki shakal ek jaisi rakhi jati hai. Backups: Gemini image → Hugging Face FLUX → Cloudflare FLUX.1.
5. **Awaazein:** Kokoro-82M (open model, Apache 2.0 licence, commercial use allowed, GitHub ke andar chalta hai, kisi website par depend nahi). Narrator aur har bolne wale character ki alag awaaz, umar ke hisaab se (bachcha, buzurg). Do awaazon ko mila kar har dafa nayi awaaz bhi banti hai. Backup: Google Gemini TTS.
6. **Music:** har video ke liye code khud naya music compose karta hai, kahani ke mood (udaas, suspense, khushi...) ke hisaab se. Kuch download nahi hota, is liye copyright ya Content ID ka koi khatra nahi. Awaaz aate hi music khud dheema ho jata hai.
7. **Video:** 1080x1920, smooth camera movement, transitions, film color grade, bade captions, bolne wale character ka naam, "Part 2 comes next" ending.
8. **Upload:** YouTube Shorts, Facebook Reels, Instagram Reels (TikTok baad mein). AI label khud lagta hai (YouTube "altered or synthetic content", TikTok "AI-generated").
9. **Schedule (insaan jaisa):** roz 6 videos, 3 din aur 3 raat mein, lekin waqt har roz badalta hai. Har video aik "time window" ke andar kisi random minute aur second par post hoti hai (PKT):
   - Din: 08:30–12:00, 12:00–15:30, 15:30–19:30
   - Raat: 19:30–22:30, 22:30–01:30, 01:30–04:30
   Har dafa platforms ki tarteeb bhi badalti hai, aur har platform ke darmiyan 2–14 minute ka random waqfa hota hai. Ye sab `config.yaml` → `schedule` mein badal sakte hain.

Ek service band ho ya limit khatam ho to bot khud agli backup service use karta hai. Sab settings `config.yaml` mein hain.

---

## Setup (aik dafa)

### 1. GitHub (free)
1. github.com par account banayein.
2. **New repository** → naam `storybot` → **Public** → Create.
3. Ye saari files repo mein daalein (ya repo ka naam Claude ko batayein, wo khud daal dega).
4. **Public kyun?** Public repo mein GitHub Actions bilkul free aur unlimited hai. Private mein sirf 2000 minute/mahina milte hain, aur 6 videos roz mein takreeban 1500–1800 minute lag jate hain, jo limit ke bilkul qareeb hai. Aapki keys/tokens **Secrets** mein rehti hain, wo public repo mein bhi kisi ko nazar nahi aatin.

### 2. Gemini API key (kahani ke liye, free)
1. aistudio.google.com → **Get API key** → Create.
2. GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `GEMINI_API_KEY`, Value: aapki key.

### 3. YouTube
1. console.cloud.google.com → naya project banayein.
2. **APIs & Services → Library** → "YouTube Data API v3" → **Enable**.
3. **OAuth consent screen** → External → apna naam/email → apni email **Test user** mein daalein → phir **Publish app** (In production) dabayein. Warna token 7 din baad khatam ho jayega.
4. **Credentials → Create credentials → OAuth client ID** → type **Web application** → Authorized redirect URI:
   `https://developers.google.com/oauthplayground`
   Client ID aur Client secret copy kar lein.
5. developers.google.com/oauthplayground kholein → upar ⚙️ → **Use your own OAuth credentials** → ID/secret daalein.
6. Left box mein scope likhein: `https://www.googleapis.com/auth/youtube.upload` → **Authorize APIs** → apne YouTube channel wala account chunein → "unverified app" warning par **Advanced → Continue**.
7. **Exchange authorization code for tokens** → **Refresh token** copy karein.
8. GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.

> ⚠️ **Zaroori:** naye Google projects se API ke zariye upload hone wali videos YouTube **Private** rakhta hai, jab tak project ka free "YouTube API audit" pass na ho. Audit form: support.google.com/youtube/contact/yt_api_form. Tab tak videos Private aayengi, aap YouTube Studio se khud Public kar sakte hain.

### 4. Facebook Page + Instagram
1. Facebook Page banayein (agar nahi hai).
2. Instagram ko **Professional (Creator/Business)** account banayein aur us Page se link karein (Instagram → Settings → Accounts Center / Page link).
3. developers.facebook.com → **Create App** → use cases: Facebook Page manage karna + Instagram API (Facebook Login ke saath).
4. **Tools → Graph API Explorer** → apni app chunein → **User token** → ye permissions add karein:
   `pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, business_management` → Generate.
5. **Access Token Debugger** mein token daal kar **Extend Access Token** dabayein (long-lived token).
6. Graph API Explorer mein us long-lived token se chalayein: `me/accounts` → apne Page ka `id` aur `access_token` copy karein (ye Page token expire nahi hota).
7. Phir chalayein: `{page-id}?fields=instagram_business_account` → jo `id` aaye wo Instagram user ID hai.
8. GitHub secrets: `FB_PAGE_ID`, `FB_PAGE_TOKEN`, `IG_USER_ID`.

### 5. TikTok (baad mein)
TikTok Developer app + Content Posting API chahiye. Jab tak TikTok aapki app audit na kare, videos sirf **Private (SELF_ONLY)** post hongi. Ye setup alag se karenge, phir `config.yaml` mein `tiktok: true` aur secrets `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_TOKEN`.

### 6. Cloudflare (tasveeron ke liye, free, card nahi chahiye)
1. dash.cloudflare.com par free account banayein.
2. Dashboard mein **Account ID** copy karein (Workers & Pages ya account home par dikhta hai).
3. **My Profile → API Tokens → Create Token → "Workers AI" template** → Create → token copy karein.
4. GitHub secrets: `CF_ACCOUNT_ID`, `CF_API_TOKEN`.

### 7. (Optional) Mazeed backups
- **Groq** (kahani ka teesra backup): console.groq.com → API key → secret `GROQ_API_KEY`.
- **Hugging Face** (tasveeron ka backup): huggingface.co → Settings → Access Tokens → secret `HF_TOKEN`.
- GitHub Models wala backup khud chalta hai, us ke liye kuch nahi karna.

---

## Test kaise karein
1. Repo → **Actions** tab → "StoryBot - 6 shorts a day" → **Run workflow** → "Only make the video, do not upload" tick karein → Run.
2. 5–10 minute baad run kholein → neeche **Artifacts** se video download karke dekhein.
3. Pasand aaye to bina tick ke dobara chalayein (upload test). Uske baad ye roz khud 6 dafa chalega.

## Monetization ke liye tips
- `youtube_privacy: private` se shuru karein, pehli kuch videos dekh kar `public` karein.
- AI label system khud lagata hai (YouTube "altered/synthetic", TikTok "AI-generated") — ye policy ke liye zaroori hai.
- Kabhi kabhi apni awaaz ya apna intro wali video bhi daalein; sirf automated content ko YouTube aksar "repetitive/inauthentic" keh kar monetize nahi karta.
