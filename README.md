# StoryBot — roz 4 Urdu kahaniyan, 100% free, auto upload

Har run mein bot khud:
1. **Kahani:** GitHub Models (free, koi key nahi) ya Cloudflare AI se **Urdu** mein nayi kahani likhta hai, abhi trend karne wale patterns par: gareeb nikla ameer, badtameezi ka sabaq, ghar ki kahaniyan, nekī ka phal, jaadu wali kahaniyan... Har dafa naye characters, jagah aur kahani (`history.json` sab yaad rakhta hai).
2. **Lambai kahani ke hisaab se:** chhoti (~1–1.5 min), darmiyani (~1.5–2 min) ya lambi (~2–2.8 min). Bari kahani khud **qist (Part 1, 2, 3)** mein ban jati hai, wahi characters, wahi shakal, wahi awaazein.
3. **Tasveerein:** Cloudflare FLUX.2 (free, 10,000 neurons/din). Pehli tasveer ko reference bana kar characters ki shakal ek jaisi rakhi jati hai. Bot roz ka free hisaab khud rakhta hai taake 4 videos limit mein rahein.
4. **3D motion:** free open model (Depth Anything V2) se har tasveer mein aage/peeche ka andaza, phir camera 3D andaaz mein chalta hai. Har tasveer se 2–3 shots (door se, chehre par zoom, pan/tilt).
5. **Effects:** barish, barf, dhool, jaadu ki chamak, chingariyan, dhund, roshni — kahani ke har scene ke hisaab se, saath whoosh aur mahaul ki awaazein.
6. **Urdu awaazein:** Kokoro-82M ki 3 awaazein (Psi, Alpha, Beta), sunane wala har nayi kahani mein badalta hai, har character ki alag pitch/speed. Kokoro na chale to Microsoft ki free Urdu voices.
7. **Music:** har video ke liye code khud naya music banata hai (copyright ka koi khatra nahi).
8. **Urdu captions** khoobsurat Nastaliq font mein, bolne wale ka naam, title aur "qist" badge.
9. **Upload:** YouTube, Facebook, Instagram (AI label ke saath).
10. **Schedule:** roz 4 videos — din mein 11:00–14:00 aur 16:00–19:00, raat mein 20:00–23:00 aur 23:00–02:00 (PKT) — har dafa random minute/second par.

Sab settings `config.yaml` mein hain (language, lengths, schedule, patterns, captions on/off).

**Zaroori keys (free):** `CF_ACCOUNT_ID`, `CF_API_TOKEN`. Kahani ke liye GitHub ka apna token khud kaam karta hai. Upload ke liye YouTube/Facebook keys (neeche steps).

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
1. Repo → **Actions** tab → "StoryBot - 4 Urdu stories a day" → **Run workflow** → "Only make the video, do not upload" tick karein → Run.
2. 5–10 minute baad run kholein → neeche **Artifacts** se video download karke dekhein.
3. Pasand aaye to bina tick ke dobara chalayein (upload test). Uske baad ye roz khud 4 dafa chalega.

## Monetization ke liye tips
- `youtube_privacy: private` se shuru karein, pehli kuch videos dekh kar `public` karein.
- AI label system khud lagata hai (YouTube "altered/synthetic", TikTok "AI-generated") — ye policy ke liye zaroori hai.
- Kabhi kabhi apni awaaz ya apna intro wali video bhi daalein; sirf automated content ko YouTube aksar "repetitive/inauthentic" keh kar monetize nahi karta.
