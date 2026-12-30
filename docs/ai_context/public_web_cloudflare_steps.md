# Putting Syndicate on the public web with Cloudflare (steps for Amyn)

Checked against Cloudflare's own documentation on 2026-12-30 (pages named at each step). Where a page did not say something, this file says "not stated" instead of guessing. Menu names change; if a name below is missing, search the dashboard for the word in bold.

> **ORDER MATTERS. Until the sign-in is loaded and switched on (`public_web.sh sitting` has finished), the ONLY thing you may do is Part 1, buying the name. Do not create the tunnel, do not add a route, and do not run any install command Cloudflare shows you: a tunnel started now would publish the site with no login, and Cloudflare's command puts the token on the command line. Our script installs and starts the tunnel itself. If a tunnel is running while the login is off, every script step refuses and tells you to run `rollback`.**

**Cost:** the domain (Cloudflare sells at the registry's price with no markup; the docs give no .com price, so read it at checkout, I expect about $10 to $12 a year). The tunnel and the free Zero Trust plan cost $0. The Zero Trust Free plan is listed as "$0 forever" with a 50-user limit; whether it asks for a card is not stated on the pricing page.

**Nothing below opens a port on your router.** The laptop makes an outbound connection to Cloudflare. If the laptop is behind a strict firewall, it must be able to reach Cloudflare on port 7844 (the tunnel guide says to check this).

## Part 1: buy the name (about 10 minutes)
1. Go to dash.cloudflare.com and create an account. Verify the email (an unverified email puts the domain on hold).
2. Open **Register domains** (dash.cloudflare.com, left menu: Domain Registration / Register domains). Type a name, press **Search**, press **Purchase** on the one you want. (Source: developers.cloudflare.com/registrar/get-started/register-domain.)
3. Pick the term (1 year is fine), fill in contact details (ASCII letters only), choose or add a payment method, tick the agreements, press **Complete purchase** (up to 30 seconds).
4. Defaults you get: auto-renew ON, redacted WHOIS where the registry allows, Cloudflare nameservers. Leave them.
Pick something plain such as `yourname-syndicate.com`. The site will live at `syndicate.<that name>`.

## Part 2: make the tunnel (about 10 minutes)
Source: developers.cloudflare.com/cloudflare-one/connections/connect-networks/get-started/create-remote-tunnel and pkg.cloudflare.com.
1. In the dashboard open **Networking > Tunnels** (it may first ask you to set up Zero Trust: choose the **Free** plan and a team name). Press **Create a tunnel**, name it `syndicate-box`, press **Create Tunnel**.
2. The page shows an install command for your operating system. **Do not run it and do not paste it anywhere.** Look for the long random string (the token) in it, and keep the page open. You will paste only that string, once, into a hidden prompt in Part 4. (Only do this part after `sitting` has finished.)
3. You do not install anything by hand: `expose cloudflare` installs `cloudflared` from Cloudflare's own apt repository (pkg.cloudflare.com), where apt checks every package signature against Cloudflare's key. It stops if the version is older than 2025.4.0 (needed for `--token-file`). I could not find a published key fingerprint to pin, so the trust is "Cloudflare's repository over HTTPS plus apt's signature check".
4. The tunnel is started only by that script, in a way that keeps the token out of `ps` and logs.

## Part 3: point the name at Syndicate and set the guard rails (about 10 minutes)
1. **Add an Access application first** (recommended for the first days; skip only if you want the app's own login alone). Zero Trust > Access controls > Applications > **Create new application** > **Self-hosted and private** > **Add public hostname**: domain = your name, subdomain = `syndicate`. Add an **Allow** policy with rule type **Include**, selector **Emails**, your own email. Do NOT use "Login Methods = One-time PIN" as the Include rule (Cloudflare lists that as a misconfiguration: it admits anyone who can receive an email). Identity provider: **One-time PIN**. Press **Create**. (Source: developers.cloudflare.com/cloudflare-one/applications/configure-apps/self-hosted-public-app.) When you later invite people, either add their emails here too (they then get a PIN email and then the app login) or delete this application.
2. Open the tunnel (**Networking > Tunnels > syndicate-box**), tab **Routes** > **Add route** > **Published application**. Subdomain `syndicate`, Domain = your name, **Service URL** `http://localhost:10000`. Press **Add route**. (Until the Access application from step 1 exists, this makes the site reachable by anyone; the app login still stands in front of it.)
3. In the zone for your domain: **SSL/TLS > Edge Certificates > Always Use HTTPS: On** (not stated whether it is on for new zones; check). Leave the SSL/TLS encryption mode at its default; Cloudflare's page recommends Full (strict) "when possible", and says nothing specific for tunnels, whose origin is plain `http://localhost`. HSTS: Syndicate already sends its own, so leave Cloudflare's HSTS off.
4. **Rate limit the sign-in page:** the zone's **Security > Security rules > Create rule > Rate limiting rules**. Free plan allows 1 rule, matching on Path only, per IP, counted over a fixed 10 seconds: name `login`, Path equals `/site/login`, more than 5 requests, action Block, Deploy. (Source: developers.cloudflare.com/waf/rate-limiting-rules.) The app has its own limits too; this just stops floods before they reach the laptop.

## Part 4: switch it on (2 minutes, one command, you type two things)
On the laptop, as you (the load prints the script's exact path; it is called here just `public_web.sh`):
```
public_web.sh sitting                       # already done if you ran it for the Tailscale address
public_web.sh expose cloudflare syndicate.<your name>
```
It asks for the token (hidden) and then for you to type **GO PUBLIC**. It stores the token in a root-only file `/etc/cloudflared/syndicate.token`, writes a service file that reads it, starts the tunnel, and runs the outside checks. If a check fails it takes the address down again by itself.
Then, on your phone (mobile data) with Wi-Fi OFF and the Tailscale app DISCONNECTED (with Tailscale on, the phone reaches the site over the tailnet and the test proves nothing), open `https://syndicate.<your name>/`. You should see the sign-in page (or the Cloudflare email-PIN page first, if you did the Access step) and nothing else. Run `public_web.sh check https://syndicate.<your name>` from any machine that is not the laptop as well.

## Undo
`public_web.sh rollback` stops and removes the tunnel service and its token file first, and only then touches the sign-in settings. In Cloudflare you can also delete the route (Tunnels > syndicate-box > Routes) or the whole tunnel.

## If you do not want to buy a name yet
Tailscale Funnel gives a free public address `https://syndicate-box.tailf03b55.ts.net/` with the same app login: enable Funnel for this machine in the Tailscale admin console (it prints a link if it is not), run `sudo tailscale set --operator=$USER` once (without it Tailscale answers "Access denied: serve config denied" to a non-root user; measured 2026-12-30), then `public_web.sh expose funnel`. Funnel cannot rate-limit and its bandwidth ceiling is not published. This laptop reaches that name over Tailscale, so the script's own check cannot prove it is public: test from a phone with Wi-Fi OFF and the Tailscale app DISCONNECTED (with Tailscale on, the phone reaches the site over the tailnet and the test proves nothing).
