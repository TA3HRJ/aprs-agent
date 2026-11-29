# Handoff — state at v3.3.17

Written for a session starting cold. `NEXT.md` is the plan and `FINDINGS.md` is
the record; this file is only *where things stand right now* and what to do
first. If it disagrees with either of those, they win.

---

## Deployment

| | |
|---|---|
| VPS | 169.58.31.240, live at aprsagent.com, systemd unit `aprs-agent` |
| running | **Python 3.12.15 since 2026-10-08 ~17:50 CEST** (deadsnakes beside the system 3.10; `/opt/aprs-agent/venv312`, same locked packages less the three <3.11 backports; all 58 offline checks pass there). The unit is unchanged; a drop-in `aprs-agent.service.d/python312.conf` points ExecStart at venv312 - delete it, daemon-reload and restart to roll back to the old `venv`. `aprs-update.sh` pip points at venv312 (backup `.bak-20261008-py312`). Before that **v3.2.162** since 2026-10-07 23:47 CEST: at 23:48, 9 cells (5 outage, 3 backbone, 1 igate), 2 alerts, 2,316 stations awaiting judgement since the 23:12:28 break end, falling as they are heard; the public map's amber bar says so (seen in the browser, 2,291). **Next read:** the AI-note label mix (F-2026-10-06-04 method, first note per (cell, since)) over a full day from 2026-10-08 ~02:00, when the awaiting count has drained - 18 notes since v3.2.156 were all `unknown/low`, too few to judge. Before that **v3.2.161** since 2026-10-07 23:17:50 CEST (deployed by `systemctl start aprs-update.service` over SSH - that works; run it after every tag). Checked 23:18-23:20: packets 3,775 in 49 s, not deaf, 7 cells meet the rule and 0 alert (v3.2.160 had opened with 946), no void needed - nothing false reached history or the missing list - and the checkpoint now holds `last_ingest_ts` and both breaks. **11:02-23:12 the agent processed no packets** (F-2026-10-07-04): no silence snapshots, no alerts, map and stats frozen; v3.2.160 at 23:12 fixed that. Before that **v3.2.159** since 2026-10-07 ~15:01 CEST (hourly timer, `Deploy OK`): venv multidict 6.9.1, no traceback, CI green, Dependabot 0 open. Before that **v3.2.158** since 11:01:59 CEST (hourly timer, `Deploy OK`). Its start logged `[silence] F-2026-10-07-02: voided 1272 missing-list entries, 5 episodes, 24071 history rows recorded while deaf` - the rows exactly as predicted; the missing count is below the 1,768 measured at 10:05 because the old process had meanwhile let the stations it heard again off the list, and the other 960 deaf-hour episodes had already cleared on their own. Live after: `silence_history` 21,630 rows, `silence_history_void` 24,071, `/api/missing` 1,660, 5 open episodes. CI (`Public text check`, `Docker build test`) green on the tag. Before that v3.2.157 since 2026-10-07. **2026-10-07 03:31-09:13 the host had no network** after an automatic kernel reboot - an OS fault, fixed and recorded outside the repo. The agent ran deaf through it and opened 776 false silence alerts (F-2026-10-07-02, fixed in v3.2.158). Before that v3.2.156 since 2026-10-06 21:05 CEST (v3.2.155 rode in with it). Before that v3.2.154 since 08:04 (v3.2.153 was skipped over, its changes ride in that one). Verified live at 15:46: all 200 links in `/api/prop` carry `suspect`, 119 were judged by the 250 km floor. **105 of the 200 are suspect** (99 jumps, 6 balloons) - more than the replay's 28 %, because a few stations alternating between two positions are flagged on every swing: STN210-10 32, STN142 26, STN205-9 17. They no longer touch baselines or openings, but they are still drawn, so half the lines on the map are now suspect ones. The operator chose fainter: v3.2.155 draws them grey and dotted. Injected-station gates (v3.2.154) apply only to packets heard after the deploy; stations already silent keep their old gate. The outside uptime check runs green |
| repo HEAD | **v3.3.21** — a Save in the web GUI reaches the running agent without Stop and Start (`live_apply.py`): changed extensions are reconfigured (AI gateway, in place) or rebuilt with their message numbers and rate windows carried, swapped into the registry and the old ones closed; the APRS-IS connection and counters stay; connection, monitor and station-AI settings are named as still needing Stop and Start. The fixed beacon also follows a hand edit of the file (30 s) and validates the APRS lat/lon form; the AI gateway's provider follows a running change (F-2026-11-29-05, `check_live_apply`). v3.3.20 — the beacon locator is saved as typed (`fixed_beacon.locator`, display only) and shown back at that length while the saved lat/lon lies in it: KM38nl stays KM38nl, not KM38nl55aa (F-2026-11-29-04, `check_locator_roundtrip` rule 5). v3.3.19 — the beacon form takes decimal degrees pasted from a map ("38.461731, 27.101139") into lat, lon or locator, turns them into the APRS form on change and shows the decimal degrees below; aprsLat/aprsLon round the whole value, so 38.9999999 is 3900.00N, not 3860.00N (F-2026-11-29-03, `check_decimal_degrees`). v3.3.18 — the web GUI's beacon locator takes 4-10 characters and sets lat/lon to the centre of the square; it used the corner, which read back after Save as the neighbouring square (KM38NL20DT -> KM38nl10) (F-2026-11-29-02, `check_locator_roundtrip`). v3.3.17 — DMWGPT acks an automatic reply (message received, I am away; PT/TR/DE/FR/IT too) or a bare sign-off (QRT/73/tnx) and does not answer it; a question using the same words is still answered (F-2026-11-25-01, `check_auto_reply`). v3.3.16 — the side feed avoids the main feed's server (shuffled addresses, the server's name from `# logresp`) and filters `g/X/X-*`; v3.3.15 had settled for the same server (F-2026-11-21-01 addendum, `check_side_feed`). v3.3.15 — a second, receive-only APRS-IS connection (port 14580, `g/` filter) fetches messages to the gateway beside the full feed; the first copy is dispatched, the other dropped; a message only it delivered is logged as `[side-feed] the main feed never delivered` (F-2026-11-21-01, `check_side_feed`). v3.3.14 — a station not in the repeater database takes each packet's position; it kept its first one since v2.7.0 (F-2026-11-19-01, `check_position_update`). v3.3.13 — audit 2026-11-18 ([AUDIT-2026-11-18.md](AUDIT-2026-11-18.md)): registry walks on the web loop iterate a snapshot (F-2026-11-18-01, `check_registry_snapshot`); the minute flush writes only stations heard that minute, a full flush hourly and at shutdown (F-2026-11-18-02, `check_registry_flush`); map wordmark 15 px as on aprsagent.com above 700 px. v3.3.12 — dnspython 2.9.0 -> 2.9.2 in both lock files (GHSA-vvf4-9x63-8xvv, zone-file parsing; not reachable via atproto). v3.3.11 — the nearest-igate/digi short answer leads with "Per my feed," instead of a trailing "(own feed)" that read as a fact about the last igate (F-2026-11-15-01, `check_lookup`). v3.3.10 — DMWGPT transmission storm: every copy of a question is acked; a repeat while the answer's resends run starts no replay; a sign-off (QRT/73/tnx) stops resends; a station that acked nothing gets no resends for 6 h or until it acks; ceiling of 24 packets per station per 5 min on resends. STN204-3 drew about 40 packets for one question (F-2026-11-14-01, `check_resend_storm`). v3.3.9 — DMWGPT and its limit: a refusal (rate, daily, AI failed) goes out once, no resends; "told" per full callsign; "how many questions" / "why wait" (TR too) answered by the code with the configured numbers and the station's wait, no token; a sent notice joins the history and the model's rules state the limit. The model had said "no fixed limit" and denied the notice; STN214-5 got one notice four times (F-2026-11-11-01, `check_rate_talk`). v3.3.8 — the card builder (`/embed/`) and the public HTML 404 page follow the family theme rule: light unless dark was chosen, localStorage "theme" (the map's key), set before first paint; the builder has the family's theme button. They had taken the device's dark setting: from a light aprsagent.com the builder opened dark (F-2026-11-02-01, `check_family_theme`). v3.3.7 — the openings card names its band: head "VHF/UHF openings" / "VHF/UHF açılımları", title and builder "VHF/UHF propagation openings"; an amateur reads "propagation" alone as HF, and the openings are direct RF to an igate, mostly 2 m, some 70 cm LoRa. Short on the card: in the 244 px QRZ column the long form takes two lines. HELP says why (`check_embed_prop` item 8, `check_embed_builder` item 5). Both cards' top line carries "Add to page" / "Sayfana ekle", a link to the builder filled in for that card (square, card, language, theme), so a pasted card carries the way to one; the QRZ biography's own line under the cards is dropped (`check_embed` item 8, `check_embed_prop` item 9). v3.3.6 — `/embed/` (and `/embed`), a card builder: a plain GET form (square, cards both/status/prop, card language, theme light by default / dark / the reader's), a live preview loaded from this server, and the iframe code pointing at `public_base_url`; the only script is the copy button. For visitors who see the cards on someone's page and want their own; the QRZ biography links to it. llms.txt names it (`check_embed_builder`). v3.3.5 — `/embed/prop?grid=KM38`, an iframe card of the propagation openings of the last 7 days with an end within 400 km (or in the field), newest four rows linking to the map, the feed at its foot; an opening stored again the same day with the same links is one row (the stored rows and the opening rules unchanged). For pages that run no script: a QRZ.com biography showed only the feed's link. Feed and card share `_prop_openings`; llms.txt lists both cards (`check_embed_prop`). v3.3.4 — Atom feed of propagation openings `/feed/prop.atom` (admin and public): one entry per stored opening of the last 7 days from `prop_history`, read off the loop; `?grid=KM` an end in the field, `?grid=KM38` an end within 400 km; links longest first, AI note labelled automated; `?lang=tr`; advertised by the map page and llms.txt. The two feeds share `_atom_response` (NEXT 6, `check_prop_feed`). v3.3.3 — a silence cell names a US weather-service warning filed in its square from 2 h before `since` on, as a candidate like a quake: map popup (⛈ line, caveat tooltip), evidence `hazards` (null past the kept week), AI-note prompt, both Telegram formats. Warnings kept in memory by square for 7 days, refilled from `hazard_history` at start; detection unchanged (F-2026-11-01-02, NEXT 5, `check_hazard_near`). v3.3.2 — the public map's header behaves as aprsagent.com's: the mark opens a large view (`<dialog>`), the title links to `public_home_url` when set and stays text when not, and a title of exactly "APRS-Agent" is set as the site's wordmark (mono, -AGENT in red); an operator's own title is left as written. v3.3.1 — the airmail A mark from aprsagent.com (aprsagent-site b62e502) in the app too: `static/logo.svg`, the PWA icons (full bleed, maskable-safe) and `aprs-agent.ico` (16-256 px; the favicon the public map serves, the exe icon). No code change. v3.3.0 — the version only; the code is v3.2.207's. Tagged 2026-10-31 after both person-to-person round trips passed on air (NEXT 25); release notes summarise the 3.2 line (`docs/RELEASE-v3.3.0-draft.md`). v3.2.207 — 2026-10-31 19:27-19:31: the first real Telegram person-to-person link and round trip from a radio passed on it, and the e-mail one radio to radio with the radio's ack (NEXT 24); v3.3.0 is next. the APRS-IS connect has a deadline (30 s) and staggers rotate's addresses 5 s apart; two deploys had been rolled back by a connect that hung (F-2026-10-31-06, `check_connect_timeout`). Stations that fall silent while their cell's episode is open now reach the missing list (F-2026-10-31-05, `check_web_guards` item 7). v3.2.206 went live on its second start — web_gui guards from an outside review, each confirmed first: `Origin: null` refused (F-2026-10-31-01), the still-off-the-air list kept when silence_state() raises (-02), a young gate's counterfactual bar includes mean + 4 sigma (-03), smtp_server without a port refused, two cross-thread dict snapshots, one bad quake watch skipped (-04); `check_web_guards`. v3.2.205 — dnspython 2.8.0 -> 2.9.0 in both pin files (GHSA-45c3-73f7-pv4m; atproto only). oauthlib GHSA-3jp2-3mrg-2vxc dismissed as server-side code (Windows file only, via tweepy). GitHub's dependency graph had been frozen at v3.2.179 (2026-10-20) - the Pillow alerts stayed open on 13.0.0 - until the operator turned it off and on 2026-10-27; settings, the auto-triage rule and dismissed alerts survived. It froze again on the very next push (the SBOM still had dnspython 2.8.0 on 2026-10-30); a second off/on rescanned it within a minute and closed both alerts. Turning the graph off also turns Dependabot alerts off, and they stay off until switched back on by hand. v3.2.204 — inbound mail to the sender's own call goes out from the IMAP `from_callsign` (EMAIL-5) as "mail: text": an igate does not gate a message whose sender it heard on RF, and sender and addressee were the same radio; the operator's EMAIL message that is not "address text" is answered with the format and acked (F-2026-10-27-05, `check_email_inbound` items 14-15). v3.2.203 — the five bridges (e-mail, Telegram, Bluesky, Twitter, WhatsApp) drop a radio's ack or rej: it had been carried on as an empty mail, post or chat message and acked back (F-2026-10-27-04, `check_bridge_acks`). v3.2.202 — admin view of the bridges: Messages tab, source "Bridge events" - per-day counts (today / 30 days, refusals first) and the last 50 refusals with who (callsign, or masked address/chat), in memory only (`_bridge_recent`), from `/api/bridges`, which the public app does not register (`check_bridge_events` item 8). `Extension.count(event, who)`. v3.2.201 — `imap.mta_log`: the inbound side also counts what Postfix refused at the door, by reason (`mta_reject_unknown_recipient`, `_relay`, `_sender`, `_helo`, `_client`, `_other`, `mta_dropped_connection`), from new lines only, rotation followed (`check_bridge_events` item 7). VPS: rsyslog `/etc/rsyslog.d/30-aprs-mta.conf` writes Postfix's reject/lost-connection lines to `/var/log/aprs-mta/mta.log` (syslog:mtalog 0640, dir 2750, logrotate weekly x2); `aprs` is in group `mtalog`, not `adm` - mail.log stays unreadable to it. v3.2.200 — bridge event counts: Telegram, the e-mail bridge and inbound mail count what they carry and what they refuse, by reason (`Extension.count`, names only), per UTC day for 60 days in meta `bridge_events`, saved at most every 30 s; `/api/counters` `bridge_events` sums 30 days (`check_bridge_events`). DMWGPT tells a station when the model gave no answer, once in ten minutes (NEXT 20, `check_ai_failure` item 5). v3.2.199 — e-mail in, person to person, off until `imap.allow_links`: with `maildir` set the IMAP extension reads the Maildir the server's own MTA delivers `CALL@mail_domain` to, every 20 s, deleting every file (no mail kept). On air only with `dmarc=pass` for the From domain in the topmost Authentication-Results from `auth_serv_id` and a From address linked to a callsign (`bridge_links`, kind email); sent under the linked call to the addressed call, the first body line (a reply's quote left out, subject as fallback), 20 an hour per address; anything else dropped silently. With it on, the e-mail bridge's person-to-person mail carries `Reply-To: <sender>@mail_domain`, so a reply goes back on air. SERVICES: "e-posta alma (bagli)". `check_email_inbound`. VPS 2026-10-27: OpenDMARC (8893) beside OpenDKIM, `milter_default_action = tempfail`, `virtual_mailbox_domains = aprsagent.com` into `/var/lib/aprs-mail/inbox/` (owner aprs) for callsign-shaped local parts only (regexp map; noreply@ is 550), Let's Encrypt cert for smtpd, ufw 25/tcp open; backups `*.bak-20261027-0706-inbound`. v3.2.198 — Windows release (pillow 13.0.0, setuptools 84.2.1 in the win32 pins). v3.2.197 — SERVICES names the Telegram bot (`@APRSAgent_bot` on the VPS, learnt from getMe) when links are open; aprsagent.com's bridges line and privacy page name it too (F-2026-10-27-03). The operator's own chat is the configured `chat_id`, so he needs no link: linking is for other amateurs. v3.2.196 — on the VPS since 2026-10-27 01:10 Telegram and e-mail `allow_links = true`, e-mail through local Postfix as noreply@aprsagent.com; aprsagent.com bridges line, privacy section 04 and help page updated. No "{" in sent message text (APRS 1.2: it starts the message number): `config.aprs_message_text()` turns `{`/`}` into `(`/`)` in the gateway's replies, the Telegram/WhatsApp/IMAP bridges and the e-mail replies (F-2026-10-27-02, `check_message_brace`). v3.2.195 — e-mail person to person, off until `smtp.allow_links`: `LINK addr` to EMAIL mails a 6-digit code to addr (masked on air as a***@domain), `LINK <code>` from the same callsign links it and mails a confirmation; `CALL text` from any station is mailed to CALL's linked address naming the sender, a linked station's own text to its own address, `UNLINK` removes. Mailed through `links_smtp_server` (default `localhost:25`, no login) as `links_from_email` - on the VPS that would be Postfix as noreply@aprsagent.com, which passes SPF/DKIM/DMARC at Gmail (tested 2026-10-27) - never through the operator's account. Limits: a callsign asks once per 10 min, an address gets 3 code mails a day, 20 code mails an hour in all, 20 person-to-person mails an hour per sender. Same `bridge_links.json` as Telegram (kind "email"). SERVICES names it when on (`check_email_links`). v3.2.194 — Telegram person to person between licensed amateurs, off until `allow_links` (panel switch "Person to person"): `/link CALL` (`/bagla`) in Telegram gives a 6-digit code for 10 min, `LINK <code>` from that callsign's radio to TGSEND links the chat to the radio's full call; a linked chat's `CALL text` goes on air under its own call (`aprs_source`), 20 an hour; `TGSEND CALL text` from a radio reaches CALL's chat; `/unlink` (`/coz`) or `UNLINK` removes it. Links in `bridge_links.json` beside the config (call, chat id, time); codes in memory (`check_bridge_links`). DMWGPT answers `SERVICES`/`SERVIS` and "which services are open" from the config - bridges, alias, open to the asker or listed calls only, off ones; HELP ends "Bridges: SERVICES" when a bridge is on (F-2026-10-27-01, `check_services_answer`). aprsagent.com DNS 2026-10-27: SPF allows the VPS, DKIM `202606._domainkey` published. v3.2.193 — bridged messages name their originator on air, chosen per bridge: `aprs_source = "own"` (from from_callsign, default, the old behaviour) or `"gateway"` (from gateway_callsign or the first trigger alias, text "CALL: ..."); Telegram and WhatsApp, panel select too; IMAP always the gateway form with the sender's address (`check_bridge_source`). The status row draws all six bridges, off ones grey; bridge-channel messages are always kept in the message history (`check_bridge_visibility`). v3.2.192 — certifi 2026.7.22 -> 2026.10.19 in both pin files (GHSA-6q48-6c7w-9gw2, critical: emSign roots with compromised intermediate keys). Pillow 12.3.0 has 41 open advisories fixed only in 13.0.0; used by the desktop GUI alone (bundled images), never imported by the web app - left for the next Windows release. v3.2.191 — the Telegram bridge relays to APRS only from the configured chat; any Telegram user who messaged the bot had been relayed under the operator's callsign (F-2026-10-26-01, `check_telegram_inbound`). Person-to-person bridges planned under KEGM Yön. Md.23 (NEXT 24). v3.2.190 — TA3PKS's GitHub account and the ta3pks/aprs-agent repository are gone (404, 2026-10-22): the links are removed from LICENSE, README and both About boxes, name, e-mail and credit text kept (operator's decision). Actions on Node 24 majors (checkout v7, setup-python v7). v3.2.189 — the repeater DB matches a listing with an SSID exactly and one without only to a station whose own symbol is a repeater; a beaconed position is kept, the type is not forced (F-2026-10-20-03, NEXT 22). The station analysis drops "null" and callsign-only organisations, new and stored (F-2026-10-21-01, NEXT 23). `check_repeater_match`. The repeater monitor is still off on the VPS (`repeater_db_path` empty). v3.2.188 — Gemini tried live with the operator's free-tier key (user env `GEMINI_API_KEY` on this PC): default model `gemini-3.5-flash-lite` (no thinking, 15-44 s per answer; `gemini-flash-latest` thought, took up to 90 s and was 503 on most calls), Lite models get no reasoning effort, the notes' AI timeout 20 -> 45 s (F-2026-10-20-02). v3.2.187 — AI providers (F-2026-10-20-02): one table in `config.py` for the gateway and the notes; Google Gemini is the default provider (free tier, `gemini-flash-latest`); Groq `openai/gpt-oss-120b` (its Llama models closed 2026-08-16), OpenRouter `google/gemma-4-31b-it:free`, OpenAI `gpt-6-luna`, Anthropic `claude-haiku-5-5`; reasoning models get their reasoning switch and room (`ai_request_params`); Puter is documented as needing a paid plan. Not live-tested beyond DeepSeek (the VPS's provider, request unchanged). Also: TA3EKM in every `Developed by` line and the HELP credit line; HELP in the aprsagent.com family look. `check_ai_providers`. v3.2.186 — DMWGPT delivery counts: each fresh answer is settled when every part is acked or given up on after the resends, and counted per UTC day as [answers, fully acked, parts, parts acked] in meta `gateway_delivery` (60 days); `/api/counters` carries `gateway_delivery` (last 30 days) for the landing page. Seeded once from `gateway_delivery_seed.json` beside the config while the meta key is empty (on the VPS built from the journal: acks are logged since v3.2.138, so counts start 2026-09-29). `check_delivery`. v3.2.185 — the embed card reads "No regional silence" when a few stations are quiet without an alert (it said "All on the air" beside "3 quiet", seen live on KM38). v3.2.184 — embeddable status card `/embed/status?grid=KM38[&lang=tr][&theme=dark]` (admin and public): silence state, a quake ring reaching the square, non-suspect propagation openings within 400 km in 3 h; self-contained, no scripts, refreshes every 5 min, link to `/?q=`; for an iframe of about 320x210. `check_embed`. v3.2.183 — `/?q=<square>` waits for a drawn map and claims the first fit-to-stations, which had undone it (seen live: the box filled, the map stayed on the world). v3.2.182 — Atom feed `/feed/silence.atom` (admin and public): announced silence alerts (episode start known) and PAGER yellow+ quake rings, newest first, max 50; `?grid=KM,KN41` filters (rings by reach), `?lang=tr`; a deaf feed is one entry saying so. Entries link to `/?q=<square>`, which the map now opens on that square; the map page advertises the feed. `check_atom_feed`. v3.2.181 — DMWGPT `STATUS [grid]` / `DURUM [grid]`: the silence state of the sender's (or the named) square from the cached cells the map shows - all on the air, regional silence with its start and k of n, igate fault - plus a PAGER yellow+ quake ring reaching the square; `STATUS KM` lists a field's alerting squares; deaf feed says unknown. `AgentManager._grid_status` is the provider (`check_status`). v3.2.180 — compressed log rotation no longer loses files when rotations outrun compression: unique temporary names, one worker in order (F-2026-10-20-01; `check_feedlog` item 8). v3.2.179 — aiohttp 3.14.3 -> 3.14.4 (GHSA-2g87-pp6c-29x5, GHSA-5wr8-gcqf-gqf3, GHSA-494j-54xm-rwp3), yarl 1.24 -> 1.25.1 which it requires; both pin files. The Windows release v3.2.179 is built from this tag. v3.2.178 — documentation only: HELP lists the gateway's built-in answers (digipeater, SWR, date/time), README current; the tag the Windows release v3.2.178 is built from. v3.2.177 — DMWGPT answers "digipeater near me" from the registry: digis heard in the last 7 days, nearest two ("digipeater near me" had reached the model, "nearest digi" the igate rule) (F-2026-10-19-02, `check_digi_near`). v3.2.176 — every packet goes out with the registered tocall `APRAGT` (aprsorg/aprs-deviceid#368, allocated by hessu 2026-10-18: one tocall for replies, acks, bridged messages and the beacon), one constant `config.TOCALL`; the gateway and bridges had sent `APRS`, the beacon `AP4GNT`. The bridges' acks are now `ALIAS>APRAGT,TCPIP*::SENDER :ackN` - they had carried the sender as their tocall and the question's own path (F-2026-10-19-01). `check_tocall`. v3.2.175 — the About box says the server is in the EU, not Germany: two IP location databases put it at Lauterbourg, France (Contabo GmbH is German), and the privacy page already said EU; the vendored leaflet.css now reaches the host byte-exact (Leaflet's SRI). v3.2.174 — DMWGPT: a provider call is bounded to 30 s with one retry (it had the OpenAI client's ten minutes, twice: one question waited 900 s for nothing), an empty answer fails by name, and after a failure a retry asks again instead of being swallowed for 10 min (F-2026-10-15-01); an SWR figure is computed, not asked - the model had told the operator SWR 2.5 reflects 4 % (it is 18 %) (F-2026-10-15-02). Public page: Leaflet from this server, not unpkg.com (gzip, a year's cache; the JS byte-identical to Leaflet's SRI - the CSS ships with CRLF endings, git normalised them in the v3.2.174 tag, so the host serves it with LF, same rules, different hash; `.gitattributes` keeps it byte-exact from the next tag; for the same reason CI's offline checks are red on the v3.2.174 tag - `check_public_site`, the CSS hash only - and green on master from 8702636), `robots.txt` (API and socket off-limits), `sitemap.xml`, `llms.txt`, an HTML 404 for pages (the API keeps its plain one); new keys `public_base_url` (canonical link and sitemap) and `public_privacy_url` (About box link), both set on the VPS. `check_ai_failure`, `check_public_site`. Outside the repo the same night: a privacy page, 404, robots, sitemap and llms.txt on aprsagent.com, a third (Yaesu FT1DR) poster on its radio switch, and the repeaters site's Leaflet off unpkg. v3.2.173 — the quake ring is drawn for every PAGER yellow+ quake inside its 24 h, a quake the agent was not counting for grey and dotted ("not counted"); watches survive a restart in meta `quake_watches` (F-2026-10-10-06: the Panama quakes were watched and never drawn - the ring went live 20 h late). v3.2.172 — Pi-Star's default position (exactly 50 N 3 W) is no position: 1,983 never-configured hotspots, 790 heard in a day, sat in the English Channel as the biggest badge over Europe (F-2026-10-10-05); dropped on start into `positions_voided` like the other placeholders. v3.2.171 — the map's badges count every station of the view heard in the last 24 h, counted on the server (`/api/clusters`) - they were the last ~2 minutes over a continent (3,000 of 29,014 over Europe) and the whole registry under 3,000 (F-2026-10-10-04). From zoom 9 every station ever heard is still drawn - the operator's point: that is what this map is for - faded by age (24 h full, 1-10 d half, older faint). v3.2.170 — positions that are not places (F-2026-10-10-03, NEXT 19): a latitude matched inside a malformed digit run is no position and the station reads "position unreadable" in the map search (two benign shapes kept: a timestamp missing its letter, one leading 0); 0/0, the 90/180 pair and north of 85.0511 N are no position, the South Pole stays (NZSP). Stored misreads and placeholders are dropped at load, every value kept in meta `positions_voided` - on a live copy 2,020 (1,845 placeholders, 175 misreads). A metric scale under the zoom buttons; from zoom 9 stations on one point are one badge listing their names. v3.2.169 — the quake ring (F-2026-10-10-02, NEXT 18): around every USGS PAGER yellow+ quake the map draws a dashed ring and counts, cumulatively for 3 h, the fixed stations on the air when it struck that went quiet, against the share going quiet farther than 1,000 km at the same moment; orange when at least 5 and p < 1e-4, grey otherwise; the epicentre dot opens the numbers. Map only, no notification (operator's choice). Watched from M5.5 at first sight because PAGER comes later; 0.4 s a scan while one is live. Replayed: Panama M7.7 10/85 against 1.5 expected, p 3e-6; 1 of 300 ordinary places/times under 1e-4 (`tools/quake_watch_replay.py`). v3.2.168 — a quake near a silence alert reaches the operator (F-2026-10-10-01, the Panama M7.7): the hourly Telegram digest carries the strongest quake candidate; a quake is matched up to the last silent station's last packet, not 10 min after the first one's threshold (it reached EJ88 by four minutes); the AI note's quake block counts the silent stations that stopped before each quake and asks for an M6+ or <=100 km quake to be named. Constructed probe E/F/G/W in FINDINGS. Detection itself was right: 85 % of Panama's stations kept beaconing. v3.2.167 — the map page (admin and public) opens in the aprsagent.com family's light paper theme; the look it had until now is the dark theme behind the family's moon/sun button, remembered per browser, system preference ignored. Purely additive: one CSS block scoped to `:root[data-theme="light"]`, a first-paint script, two buttons, a click handler - the old CSS is untouched (`check_map_theme`). **To undo:** a visitor presses the button; for everyone, `git revert` the v3.2.167 commit, bump VERSION to 3.2.168, tag, `systemctl start aprs-update.service` (do not rely on deleting the tag: the host's fetch may keep it). v3.2.166 — the silence AI note no longer calls one mains failure with backup-power stragglers "unknown": whether the onset facts agree (most of the silent set in the opening, none back) is decided in code and stated to the model (F-2026-10-06-04; constructed cases A/B/C now outage/outage/unknown). v3.2.165 — AUDIT-2026-10-08 optimisation and interface, one tag (O1: batch releases): the map's least zoom follows its box so the world view has no dark bands; the tab caption and, on a phone, the amber bar are one line until tapped; the public phone stats bar is one row; a remembered legend toggle hides suspect links; the missing list groups by square; HELP explains how an alert and an opening are decided (TR/EN); `log_compress` gzips rotated feed logs (host: 28 copies ≈ a week); CI also runs on 3.12/3.13 (reporting). `check_ui_audit.py`. v3.2.164 — AUDIT-2026-10-08 F5/F7/F8: `tools/replay_feed.py` replays a raw packet log through the live ingest and opening rules (use it for propagation measurements; `packets.log*` on the host hold ~37 h), and `check_feed_replay.py` runs a real-shaped synthetic feed in CI - it fails on v3.2.159 with `TypeError` x30, the bug of F-2026-10-07-04; successful Telegram/SMTP sends leave a `[notify] ... sent` line; voided silence rows keep the 14-day retention. F9 (PC backup pull retries 6 x 30 min and says when the host is unreachable) is outside the repository. Every fix item of the audit is now done. v3.2.163 — AUDIT-2026-10-08 F1/F2/F4: every long-running loop (log, persist, silence, health, monitor, station-AI) is restarted when it dies, with backoff; the beacon and gateway status loops are guarded and their tasks held; a thread ends the process for systemd if the log task stops turning for 180 s (only under systemd); the operator is told on the notify channel when the agent is deaf for 15 min, when it hears again, and when a loop dies 3 times in 30 min; every offline check runs in CI on Python 3.10 (`checks.yml`). F3 is on the host: `aprs-update.sh` says Deploy OK only when packets grow across 60 s, otherwise rolls back and lists the tag in `/var/lib/aprs-update.bad-tags` (not when DNS is down). The host reboot test passed 2026-10-08 07:04. v3.2.162 — after a break a station is judged once listened for one interval, not three, and the map's amber bar says how many stations are not judged yet since the feed came back (F-2026-10-07-06; the operator saw an empty map and called the rule wrong). v3.2.161 — breaks in the feed and the last packet really heard are checkpointed and restored, because the own beacon keeps the newest stored `last_seen` fresh and hid v3.2.158's eight deaf hours: v3.2.160 opened with 946 alerting cells (F-2026-10-07-05). 11:02-23:12 is a known deaf period, its record void to 23:50. v3.2.160 — fixes v3.2.158's regression: a reused variable name in `ingest()` raised on the first RF-gated packet and ended the log task, so from 11:02 to the fix the live agent counted 0 packets and judged no silence (F-2026-10-07-04). One packet's failure now stays with that packet, and the log task survives its trackers. v3.2.159 — multidict 6.7.1 -> 6.9.1 in both pin files for GHSA-54p9-h82j-f925 (Dependabot #14, #15): a C-extension leak in `x | md.items()` and `md.items() - x`, which neither aiohttp, yarl nor the application evaluates - moved as a cheap patch step, wheels exist for cp310 and cp313-win32; dry-run on the VPS changes only multidict. v3.2.158 — a process that never heard a packet is deaf; time the agent did not listen is not station silence (every break walked, not only the newest); a missing-list station not listened for since a break stays as `unknown` instead of "back on the air"; the 2026-10-07 deaf hours (03:31-09:45) leave the record at start-up - missing-list entries to meta `missing_voided`, history rows to `silence_history_void`, both reversible (F-2026-10-07-02). Also `tools/check_public_text.py` in CI on every push: user documentation without development history or internal markers, and the server details of a second user's account never in the repository (F-2026-10-07-03). Credits are not its business and are not to be touched. v3.2.157 — hiding the settings column no longer leaves the right of the map without tiles: Leaflet now hears every resize of its own box, not only the window's (F-2026-10-07-01). A Stats button in the admin header, shown only where the web server in front of the panel serves a visitor report at `/stats/` (HEAD probe, login redirect not followed); other installs never see it. The report had never been linked anywhere and was reached by bookmark. v3.2.156 — the silence AI note's timing context is balanced: drop-outs and one outage on backup power given equal weight, backup power named generically, and "unknown" unless the facts agree (F-2026-10-06-04). v3.2.155 — suspect propagation links are drawn grey, thin and dotted at the faintest tier's weight, with a legend line, so they never read as a coloured distance tier. v3.2.154 — stations injected over the internet under another login (`TCPIP*,qAS,<login>`) are recorded as gated by `TCPIP/<login>` and count as internet: a cell of them has no local witness and is not announced. Records already silent keep their old gate until heard again (F-2026-10-06-03). v3.2.153 — propagation floor 300 -> 250 km, and suspect links (position jumps, balloons) kept out of gate baselines and openings while staying on the map; replayed over 29 h: openings about 44 -> 90 a day (F-2026-10-06-02). The operator's own review of NEXT 15. v3.2.152 — Messages tab callsigns lead to the station on the map (its last known position: a message carries none). Propagation rules are frozen until a fresh review (NEXT 15, F-2026-10-05-06). v3.2.151 — the still-off-the-air list (1,692 entries on 2026-10-05, 300 over a month old; entries leave only when heard, by the v3.1.0 Colombia design) shows the last 7 days by default with show-all one click away, and its callsigns and cells lead to the map. v3.2.150 — silence alerts are announced only after holding 10 min and an episode survives a dip under an hour: replayed -38 % onsets. Watch the daily `[silence] ALERT` count against 134 on 2026-10-04. v3.2.149 — the silence evidence bundle carries the onset facts, says what `since` is, names backup power, and tells per station whether its gate fell silent first; the opening window is the first station's own interval (F-2026-10-05-04). v3.2.148 — silence alerts state when their stations stopped: spread and opening from last packets, stations back during the episode, and that UPS/battery/solar stagger one outage; the AI note gets the same facts (F-2026-10-05-03, corrected). v3.2.147 — the map search also takes a locator (KM, KM38, KM38nk) and opens the silence cell drawn there; a click on a silence alert row goes to its cell and opens its popup, from any tab. v3.2.146 — a callsign search on the map, aprs.fi style (`TA3HX*`), over the whole registry via `/api/search`: newest first, 20 at most, NOLOOKUP calls left out, positionless ones marked; 35 ms for a prefix query on 298,728 calls, 0.1 ms exact, ~100 ms with a leading `*`. v3.2.145 — the About box's Data note shows in admin too, whenever `public_contact_email` is set (the operator looked for it there and took the change for undeployed); six checks moved to `asyncio.run()`, ending the `_resend` "Exception ignored" noise. v3.2.144 — a weather or igate question that names a place the gateway cannot read (town, ZIP, `Izmir'de`) is answered "from you (I can't read place names)" instead of a bare "from you" (F-2026-10-04-02). v3.2.143 — tweepy is optional: `requirements.txt` no longer installs it, and the Linux lock drops it with requests, requests-oauthlib, oauthlib, urllib3 and charset-normalizer, which only it used. The Windows build keeps it. **Root-level `test_*.py` are not tests: `test_twitter.py` posts a real tweet with the live keys in `aprsconfig.toml`.** v3.2.142 — urllib3 2.7.0 -> 2.8.0 in both pin files (three advisories); oauthlib held at 3.3.1, its four alerts dismissed as server-side code an OAuth client never runs (Twitter is off). v3.2.141 — stored times older than today show their date (F-2026-10-04-01); a data note in the public About box, driven by the new `public_contact_email` setting (set on the VPS 2026-10-04). The landing page's own Data section is outside the repo. v3.2.140 — the model's rules now say the answer may be transmitted on amateur radio by other stations' igates and must be fit for the amateur service (no advertising, profanity, propaganda, music, hidden encoding); `check_amateur_content`. Also `.github/workflows/uptime.yml`: every 10 min GitHub checks `map.aprsagent.com/api/counters` from outside, `running` true and the packet count growing over 90 s; a failed run emails the account. v3.2.139 — a sender heard through a digipeater but stamped `qAS` counts as RF: the test answer says "heard on RF, into APRS-IS at X" instead of "via APRS-IS", and the first part waits the turnaround (F-2026-09-29-01). v3.2.138 — an answer part that draws no ack is resent 40/60/120 s apart; 3 s before the first part to an RF sender; replays no longer send parts back to back (F-2026-09-28-01). v3.2.137 date and time from the clock; v3.2.136 igate answer in one packet; v3.2.135 the row cap spares the gateway's conversation (F-2026-09-27-01) |
| APRS-IS login | `TA3HX-5` since 2026-09-17 (was `TA3HRJ-5`); the software side of the callsign change shipped in v3.2.116, plan outside the repo in `CALLSIGN-TA3HX-APRS-AGENT.md` |
| bridge aliases (live) | Since 2026-11-29 the VPS config names each bridge `DMW..`: e-mail `DMWEM` (from `DMWEM-5`), Telegram `DMWTG`, Bluesky `DMWBS`, WhatsApp `DMWWA`, X `DMWTW`; the old `TGSEND`/`BSKYSEND`/`WASEND`/`TWSEND` stay as second aliases, `EMAIL` was dropped (public service's address; F-2026-11-29-01). Live config only: the software defaults are unchanged. The landing page guides use the new names. |
| neighbours on the VPS | Since 2026-09-28 the VPS also hosts a public web SDR and a 44Net tunnel, and the old `ta3hrj` host names redirect (301) to the `ta3hx` ones. None of it carries the agent's traffic; the SDR is capped so it cannot starve the agent. Host details are kept outside the repository |
| DB backup | nightly 04:17, `/usr/local/sbin/aprs-db-backup` from `/etc/cron.d/aprs-db-backup`, online backup API + integrity_check, 7 kept in `/var/backups/aprs-agent`; since 2026-09-30 a copy is pulled daily to the operator's PC, outside the repo, integrity-checked, 7 kept - six pulls 09-30 to 10-05, all `integrity ok`, 88.6 to 91.4 MB. Never `cp` the live file: since v3.2.130 the database is in **WAL mode**, and while the agent runs committed data can sit in `-wal` beside it. The `-wal` file comes and goes as connections close; ask `PRAGMA journal_mode`, not `ls` |
| watching | **First:** on the next restart after a long break (a reboot, an outage), no `[silence] ALERT` in the first scan and no mass "back on the air" - v3.2.158 has only been seen on a 10 s restart. The silence and AI-note label reads below are skewed for 03:31-09:45 on 2026-10-07; read them from after. A health check after the outage (host, domains, certificates, site, admin, repo, backups) was clean. **Read 2026-10-06 20:30 (F-2026-10-06-04):** silence alerts 134 -> 87 a day after v3.2.150, as the replay predicted. **The AI note over-corrected:** since v3.2.148, 73 % of notes said `power_outage/medium` (was 98 % `unknown`); v3.2.156 rebalances the wording. **Read 2026-10-08 (F-2026-10-06-04):** since v3.2.156, 40 of 40 AI notes `unknown/low`; their facts (spreads 7.5-21 h) justify it, and constructed alerts showed the note could not call a tight opening with backup-power stragglers an outage; fixed in v3.2.166. Watch the label mix again once such an episode occurs. **Next reads:** propagation openings - read 2026-10-08 and corrected by a replay of the raw feed (F-2026-10-08-01): on the same hours the 250 km floor takes openings 19.7 -> 33.7 a day (+70 %), suspect links (42 % of flagged, nearly all position jumps) cost about 4.5 a day; the live before/after looked flat only because these days are quieter. Nothing open here unless the operator wants the jump share looked at. **Open decisions:** F-2026-10-05-05 levers 2 (one novel station) and 3 (young cells); the gate rule and 2 m/LoRa split for propagation (NEXT 15). Standing: the daily `[health] rss` line; `health.smtp` in `/api/info` |
| RF field tests | **Resend proven on air, 2026-09-30 08:11 CEST** (v3.2.139): TA3HX-7 `TEST` via `qAR,TA3HX-10`; part 59903 left 3 s after the question and was acked in 6 s; part 59904 drew no ack, was resent at +40 s and acked 5 s later. Still unmeasured: whether 3 s of turnaround is enough on its own - the lost part here was the second, not the first. v3.2.137's date/time answer has not been field-tested since the tests paused on 2026-09-28. Do not restart them unasked, and do not assume which radio, TNC or app is attached when they resume — the test setup changes between sessions; read it off the packet log (path, tocall) or ask |
| waiting on others | **Tocall** — done: APRAGT allocated 2026-10-18, in use from v3.2.176. **APRSSwift's ack** — on 2026-09-27 its RF `Test{001` drew replies but no RF ack (the Anytone acks in 6 s); the only acks for 59892/59893 came 1.5 h later over APRS-IS from aprs.fi's app (`APFII0`) under the same call. Its author has since released an update, and the 2026-09-28 tests ran on it; **none of them put a TA3HX-4 packet into APRS-IS** (packets.log, 2026-09-29), so whether the update acks is not known. If it does not, v3.2.138 resends each part three times though it arrived — expected, not a fault. **DMWGPT in WB2OSZ's "APRS Information Services" list** (how.aprs.works) — not sent: the address on the page bounced and the APRS Foundation's contact form, which runs the site, would not accept the message (both 2026-09-29). No working route known; draft kept outside the repo. **The data contact** is set on the VPS (`public_contact_email`) and shown on both About boxes and on the landing page |
| deploy | commit → push master → tag `vX.Y.Z` → `systemctl start aprs-update.service` on the VPS (over SSH; it works). The script says `Deploy OK ... (paketler A -> B)` only if packets grow, else rolls back and lists the tag in `/var/lib/aprs-update.bad-tags`. **Batch changes into few tags** (AUDIT-2026-10-08 O1): each start costs 15 min of silence judgement |
| every tag | **must** carry a `config.VERSION` bump |

**Doc-only commits do not reach the VPS**, because `aprs-update.sh` deploys
tags and nothing else. That is right for `docs/`, which nobody reads there —
but `README.md`, `HELP.html` and `aprsconfig.toml.template` ship with the app,
so a correction to those should be carried by the next tag rather than left
sitting on master. v3.2.95 exists partly to do that.

Moving a tag is allowed and the updater copes: `git push origin --delete <tag>`
then re-tag. Doc-only commits do not need a tag.

`aprs-update.sh` only deploys tags matching `vX.Y.Z` exactly, installs against
`requirements-lock-linux.txt` as constraints, restarts, then polls
`/api/status` for up to 90 s and reports `Deploy OK: <tag> calisiyor` or fails
loudly.

**Build output is present again and is current.** `build/` and `dist/` hold the
v3.2.100 artefacts, rebuilt 2026-08-31. They were deleted on 2026-08-26 when
they were 461 MB of stale output thirty versions old, and that is the state to
return them to once a release is out — *stale* build output is the hazard, not
build output. `pyinstaller aprs_agent.spec --noconfirm` regenerates them; both
`build/` and `dist/` are gitignored, as are the release zips.

**The repo on the VPS belongs to `aprs`, not root.** Run git there as
`sudo -u aprs git -C /opt/aprs-agent …` rather than adding a `safe.directory`
exception for root.


### Consistency, last audited 2026-08-26 at v3.2.95

Versions aligned across local, GitHub, the VPS and the running API. Every
hardcoded `3.2.x` string in the source is a historical provenance comment and
correct as written — do not "fix" them. `DEFAULTS` and
`aprsconfig.toml.template` agree on all 112 keys. `README.md`, `HELP.html`,
`aprsconfig.toml.template`, `config.py`, `station_db.py` and `web_gui.py` were
verified byte-for-byte identical between `git show HEAD:` and the VPS.

**Two figures still unmeasured**, both in the README's Silence Map row and both
predating v3.2.93's weather exclusion, which changed cell composition: *"23 of
36 cells"* (F-41) and the *"under 35 %"* novelty threshold.

---

## Releasing to Windows

**Published 2026-10-31: [v3.3.0](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.3.0)**
— `aprs-agent-v3.3.0.zip`, 60.3 MiB, 248 files, sha256
`2B9ADF92C0E5426EF54E6BC2660B8859201288B36ABC98FFB2623A1B6C2BE8A2` (GitHub's asset
digest matches), same file list as v3.2.198. Notes in `docs/RELEASE-v3.3.0-draft.md`.
`gh release create` was refused by the auto-mode classifier; the operator ran it.
`/releases/latest` resolves to v3.3.0.

**Published 2026-10-27: [v3.2.198](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.198)**
— `aprs-agent-v3.2.198.zip`, 60.2 MiB, 248 files, sha256
`BE38EB5FA4FD5F017989893ACE04440B57F4DB2988A1BC104DCAC796D614E25B`. Notes in
`docs/RELEASE-v3.2.198-draft.md`. Pillow 13.0.0 and setuptools 84.2.1 in the
win32 pins; the Linux lock followed in v3.2.200 (the VPS runs 3.12 from
venv312; the first note here said 3.10, read off the old venv). Level with
the VPS.

**Published 2026-10-20: [v3.2.180](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.180)**
— `aprs-agent-v3.2.180.zip`, 60.0 MiB, 250 files, sha256
`DD9435513A1907AE129D9EE2676FA1B8B45E86283795D0EB8F8FAD07CA149817` (asset digest
matches). Notes in `docs/RELEASE-v3.2.180-draft.md`. Against v3.2.179 only the
executables and `base_library.zip` differ. Level with the VPS.

**Earlier the same day: [v3.2.179](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.179)**
— `aprs-agent-v3.2.179.zip`, 59.9 MiB, 250 files, sha256
`307947F7816C120942376D8F422E94996C533471DFDC50067E87DA54AE46E283` (GitHub's asset
digest matches). Notes in `docs/RELEASE-v3.2.179-draft.md`. Level with the VPS.
Built from a `core.autocrlf=false` export of the tag with its own pin file
(aiohttp 3.14.4, yarl 1.25.1 pure wheel, cryptography 48.0.1); root files
identical to the tag; web exe smoke-tested (version, bundled Leaflet SRI).

**Before that, 2026-10-08: [v3.2.165](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.165)**
— `aprs-agent-v3.2.165.zip`, 59.8 MiB, 248 files, sha256
`9C833A9226C4FC7A7ADEEFF40478A08150F210458B5B8367DDFB46612DE4F965`. Notes in
`docs/RELEASE-v3.2.165-draft.md`. Level with the VPS. Built from a clean
export of the tag with the tag's own pin file (multidict 6.9.1); all 124
exported files matched their blobs, the 22 shipped repository files matched
the tag, both executables carry 3.2.165. Against v3.2.130: same 248 names,
18 CRC differences, all explained in the draft. The v3.2.158-159 ingest
fault never reached a Windows build.

The v3.2.130 block below is history.

**Published 2026-09-24: [v3.2.130](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.130)**
— `aprs-agent-v3.2.130.zip`, 59.7 MiB, 248 files, sha256
`CD8D8356A7A151BE32EB426B14F65924327B21A46AF5AE2BC6870821F660C156`. Notes in
`docs/RELEASE-v3.2.130-draft.md`. One tag behind the VPS: v3.2.131 changes
only the email extension. **Built with pins from `62578d1`**, one commit
after the tag, to take httpx2 2.13.1 past three advisories; the pin file is
not shipped and every shipped file matched the tag. v3.2.116, v3.2.119 and
v3.2.125 were published in between, each with its own draft in `docs/`.

Dependabot alerts are on since 2026-09-24. 0 open as of 2026-10-07
(multidict #14/#15 closed by v3.2.159; the cryptography ones on the win32
file were dismissed, see below).

The v3.2.115 block below is history.

**Published 2026-09-19: [v3.2.115](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.115)**
— `aprs-agent-v3.2.115.zip`, 59.6 MiB, 248 files, sha256
`2EBB1EF260AB0C308CA980615B6066B9E1FEC88FFEEE7E5C5E08EE220DB3AA06`. Notes in
`docs/RELEASE-v3.2.115-draft.md`. The download was level with the VPS at the
time.
Built as RELEASE-HOWTO describes: an autocrlf-free export with 82/82 files
identical to their blobs, 10/10 shipped text files identical, and the built
binary reporting 3.2.115.

**Published 2026-09-16: [v3.2.111](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.111)**
— `aprs-agent-v3.2.111.zip`, 59.6 MiB, 248 files, sha256
`3354E5DDE2E1397DB6F8A4A951C96465E2766A13688C84E7CCF95C457C3BBC4F`. Notes in
`docs/RELEASE-v3.2.111-draft.md`, `## Body` section only. **The download is
level with the VPS again**, carrying v3.2.108 to v3.2.111.

**The first archive whose files match its tag byte for byte.** Built from a
`git -c core.autocrlf=false archive` export; every exported file and every
shipped root and static file compared against its blob. The v3.2.107 archive
had carried README, HELP and the template with CRLF. RELEASE-HOWTO has the
procedure and the shell trap that nearly stopped a correct build.

**The 32-bit build is capped at cryptography 48.0.1**, the last release with a
win32 wheel; CVE-2026-69247/69248/69249 remain in it while the VPS runs 50.0.1. **None is reachable there** (checked 2026-09-29): 69248/69249 are in X.509 verification and nothing in the 32-bit environment calls it — atproto uses cryptography for ECDSA keys and signatures only, TLS goes through the stdlib `ssl` module. PyPI that day: still no win32 wheel for 49.0.0-50.0.1. Dependabot #1 dismissed 2026-09-24 as tolerable risk, #2/#3 on 2026-09-29 as not used; a new cryptography alert on this file needs only the same check, not a new investigation.

The v3.2.107 block below is history.

**Published 2026-09-07: [v3.2.107](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.107)**
— `aprs-agent-v3.2.107.zip`, 58.2 MiB, 240 files, sha256
`6A1B02E5A2AF6CE90686A6885165693FF4B426E2E2113C93CE11484997D91832`. Notes in
`docs/RELEASE-v3.2.107-draft.md`, `## Body` section only. **The download was
level with the VPS at the time; the VPS has since moved to v3.2.110, so the
published archive lacks v3.2.108-110 (AUDIT-2026-09-15 §6).** v3.2.104-106 have no archives of their own; their code
is in this one.

`build/` and `dist/` were deleted before building, which is the routine now
rather than a precaution.

**This release is why the diff step says CRC and not size.** Against v3.2.103,
`aprs-agent/aprs-agent.exe` came back **byte-for-byte the same length with a
different CRC** — the only change reaching the CLI is the version string, and
`3.2.103` and `3.2.107` are the same number of characters. A size comparison
would have reported that executable as unchanged and been wrong about the one
file whose version number is the point.

The rest of the routine, all verified from the artefact:

- both `.exe` 32-bit by PE header; the built binary's `/api/info` says `3.2.107`
- 240 files each way, nothing added or removed; five differing by CRC —
  `static/index.html` (+2530, the phone work), `aprs-agent-web.exe` (+351),
  both `base_library.zip` (same size, internal timestamps), and the CLI above
- all four shipped root files match `git show v3.2.107:`
- no `aprsconfig.toml`, no `*.db`, no loose `.py`

**Published 2026-09-06: [v3.2.103](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.103)**
— `aprs-agent-v3.2.103.zip`, 58.2 MiB, 240 files, sha256
`8B8ABA7E38D9FAA3B472FD225A75343D6BB4F07746754F5CE714FA2CB7E888DC`. Notes in
`docs/RELEASE-v3.2.103-draft.md`, `## Body` section only. **The download is
level with the VPS.**

`build/` and `dist/` were **deleted before building**, which is the fix for the
trap named below rather than a precaution against it.

Verified before publishing, all of it from the artefact rather than from the
build log:

- both `.exe` 32-bit by PE header; the built binary's `/api/info` says `3.2.103`
- diffed against v3.2.100 **by CRC**: 240 files each, nothing added or removed,
  five differing — the two executables, the two `_internal/base_library.zip`
  (identical size, changed internal timestamps; this happens on every rebuild
  and is not a change), and `static/index.html` at +2552 bytes, which is the
  frontend work of v3.2.101–103 and is what proves it reached the archive
- all four shipped root files match `git show v3.2.103:`
- no `aprsconfig.toml`, no `*.db`, no loose `.py`

**Published 2026-08-31: [v3.2.100](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.100)**
— `aprs-agent-v3.2.100.zip`, 58.1 MiB, 240 files, sha256
`C604CC8C7FC1E2AF60C2BE427F060ECB52E17526327BF1FED563D3D6FAB988A8`. Notes in
`docs/RELEASE-v3.2.100-draft.md`; only the `## Body` section was published, so
the draft's scaffolding stays out of the public page — v3.2.97's release
carries the whole file including "Suggested release name", which is what not to
repeat.

v3.2.98 and v3.2.99 have no archives of their own and need none: their code is
in this one. **The download is level with the VPS again**, for the first time
in this cycle.

Verified before publishing, and all of it belongs in the routine:

- every shipped root file compared against `git show v3.2.100:` — all four match
- the built executable's own `/api/info` reports `3.2.100`
- both `.exe` confirmed **32-bit** from the PE header, not from the interpreter
  that was invoked
- the archive diffed against v3.2.97 by **CRC**, not size: 240 files each,
  nothing added or removed, four files differing — the two executables and the
  two `base_library.zip` they carry
- no `aprsconfig.toml`, no `*.db`, no loose `.py`

**Watch the build output's dates.** `dist/` held complete, plausible v3.2.97
executables dated 26 August; a zip made before the rebuild finished would have
shipped them under the new tag and looked entirely normal.

**Published 2026-08-27: [v3.2.97](https://github.com/TA3HRJ/aprs-agent/releases/tag/v3.2.97)**
— the first Windows release since v3.2.67, thirty versions earlier, because
the process was written down nowhere. It is written down now:
**`docs/RELEASE-HOWTO.md`**, with the last release's body in
`docs/RELEASE-v3.2.97-draft.md`.

There is no CI for it. `docker.yml` builds and smoke-tests the container and
nothing else.

**This machine can now build one**, which it could not before:

| | |
|---|---|
| interpreter | `C:\Python313-32\python.exe` — 32-bit, matching the pin |
| dependencies | `requirements-build-win32.txt`, every version resolved exactly |
| publisher | `gh` CLI, logged in as TA3HRJ, token in the OS keyring |

`gh` lives under `%LOCALAPPDATA%\Microsoft\WinGet\Packages\GitHub.cli_*\bin\`.
The bare name works in a fresh terminal but not in a shell that predates the
install.

**Three things about the archive that cost time to learn:**

1. **Zip the target folders *and* four files from the repo root** —
   `README.md`, `LICENSE`, `HELP.html`, `aprsconfig.toml.template`. Zipping
   `dist/` alone looks complete and ships **without the licence**
   (F-2026-08-27-01).
2. **The Desktop GUI does not belong in the main zip.** It has its own release
   line, currently `v2.8.3-desktop-final`. Dropping it took v3.2.97 from 90.0
   to 58.1 MiB — *smaller* than v3.2.67 despite a CPython 3.8 → 3.13 move.
   The README now says where to get it; it did not before, which was a
   breakage this change created.
3. **Diff the archive against the last published one before publishing.**
   `gh release download <prev> --pattern "*.zip"`, then compare listings. On
   v3.2.97 that caught the missing licence and explained the entire size
   change. It is not optional, and it is not the operator's job — the operator
   had to say so.

**Known and accepted:** yarl's compiled URL quoter has no 32-bit wheel for
CPython 3.13, so encoding runs pure Python — 0.21 µs per URL, once per HTTP
request, never during APRS ingest. A real regression against v3.2.67 whose
cost is below anything this application can notice. Named rather than hidden.

---

## The guard rail

Fifty-three checks in `tools/`, each one born from a live failure. Run them all
before tagging:

```
for c in tools/check_*.py; do python "$c" >/dev/null 2>&1 \
  && echo "  ok   $c" || echo "  FAIL $c"; done
```

**On a fresh machine most of them fail with `ModuleNotFoundError`**, which is
the environment and not the code: they import the app, so they need its
dependencies. `python -m venv .venv` then `.venv/Scripts/python.exe -m pip
install -r requirements.txt` (`.venv/` is gitignored), and run them with that
interpreter. On Windows a bare `python` may be the Microsoft Store alias.

Thirty-seven run offline, in about five minutes. **`check_prop_bundle.py` needs a live feed** — but *not* an
admin API, which is what this file used to say. `/api/prop` and
`/api/prop/evidence` are both on the public app, so it runs from anywhere:

```
python tools/check_prop_bundle.py --base https://map.aprsagent.com --max 12
```

**Run it on a warm ring, and read its first line before its last.** The link
buffer is `deque(maxlen=500)` with no time window, so at the measured rate of
**22 links an hour it holds about 23 hours** of history once full — but a
restart empties it, and everything below follows from that.

Measured 2026-08-31/09-01, sampling `/api/prop` every ten minutes for two
hours from a cold start:

| | |
|---|---|
| ring fill | 22 links at 1 h → 84 at 3.8 h, still climbing toward 500 |
| pairs with more than one record | 9 of 50 (18 %) |
| median gap between records of a pair | **904 s** — a beacon cadence, three times the tolerance |
| gaps inside the 300 s tolerance | 1 of 20 (5 %) |
| first repeating pair enters the ring | at **~1 hour** of fill, and stays |

So the two runs that reported `0 of them from pairs that repeat inside the
300 s tolerance` were both taken minutes after a restart — the v3.2.98 deploy
and the v3.2.99/v3.2.100 restarts. **That line reports the state of the ring,
not the state of the code**: it means the buffer is still cold, not that the
timestamp assertion failed or that it was skipped by bad luck. Of thirteen
samples the assertion would have run on the last seven consecutively; the six
misses were the cold phase, in order, and not a one-in-three chance.

`NOTHING CHECKED: no anomalous links in the buffer` is the harder version of
the same message and does exit non-zero, which is F-2026-08-25-02 working as
intended.

The rule that follows: after a restart, wait for the ring rather than for the
clock. One hour is about right, and the check's own first line is what
confirms it.

or on the VPS against `http://127.0.0.1:8080`, which is the default.

| check | what it defends |
|---|---|
| `check_unreachable` | statements after return/raise — a severed constructor cost a day of silent failure |
| `check_ascii` | accent folding, 4 of its 12 cases from real broken words |
| `check_replay` | a repeated question is answered again, not met with permanent silence |
| `check_selflookup` | the position lookup serves only the sender, and never without an age |
| `check_weather` | distance and age always present; no city guessed; a spent quota still answers |
| `check_health` | the badge cannot claim "active" about a module that is failing |
| `check_signature` | no callsign sign-off reaches the air; Turkish "de"/"da" survives |
| `check_signal_report` | a service with no receiver never reports 5x9; a test is answered from the packet |
| `check_watch_survives` | a background loop cannot die in silence, and one bad scan does not end the watch |
| `check_notes_survive` | an episode restored across a restart keeps the note that belongs to it |
| `check_message_history` | the gateway's own conversation is kept; the world feed is not archived |
| `check_stop` | a stop cannot report success without happening; no second agent over a live one |
| `check_cells_lock` | the cell cache's lock is per event loop; a packet is not one of our errors |
| `check_login_collision` | a bare APRS-IS login warns: another device of yours under it goes unseen |
| `check_callsign_shape` | "TA*" admits Turkish stations, not TACTICAL — in three places, not the fourth |
| `check_feedlog` | packets never reach journald, errors always do |
| `check_coords` | no position off the Earth enters, by either door |
| `check_prop_ts` | the evidence bundle answers with the link that was asked for, at both doors |
| `check_deaf_gate` | a gate that can no longer flag is reported, not left to go quiet |
| `check_fixed_geometry` | a gate's own repeated distance cannot supply its own second sender |
| `check_opening_state` | an absent opening never reads as a negative finding |
| `check_event_broadcast` | a weather warning is never counted as a station that fell silent |
| `check_silence_ratio` | the ratio counts operators, and can rise as well as fall |
| `check_hazard_record` | a warning that beacons for an hour is one row, read from the live packet |
| `check_prop_bundle` | the evidence bundle cannot judge an event with numbers that event wrote |
| `check_silent_catch` | an empty catch in the page never swallows a fault in the page's own code |
| `check_ai_note_latency` | every silence AI note says how long it took, success or failure, without reading as an error |
| `check_resend` | an answer part that draws no ack is sent again; RF senders get a turnaround pause; parts are never sent back to back |
| `check_time_answer` | the date and time come from the clock, Turkish time only for a sender in Turkey, and a question that mentions time still reaches the model |
| `check_timestamp_date` | a stored time older than today carries its date - Messages, station first seen, off-the-air last seen (F-2026-10-04-01) |
| `check_privacy_note` | the public About box's data note is config-driven (`public_contact_email`), hidden without a contact, and states the retention the code enforces |
| `check_optional_tweepy` | the program imports and starts without tweepy; enabling Twitter without it fails with "pip install tweepy"; the Linux lock pins nothing only tweepy needs; the Windows build still bundles it |
| `check_event_loops` | no check drives its coroutine with `get_event_loop().run_until_complete`, which strands the 40 s resend tasks and buried real tracebacks under "Exception ignored ... no running event loop" |
| `check_station_search` | the map's callsign search: `*`/`?` wildcards, case-insensitive, exact without a wildcard, at least three literal characters, newest first, positionless stations kept and marked, NOLOOKUP calls left out; `/api/search` on both apps and not under `/api/stations/` |
| `check_map_locator` | a Maidenhead locator in the map search frames its square (Maidenhead arithmetic checked against a Python reference) and opens the silence cell there; every alert row leads to its cell |
| `check_onset_facts` | a silence alert's timing is stated as facts - spread and opening from last packets, returns during the episode - with UPS/battery/solar named, in the popup and the AI context; no "argues against one outage" |
| `check_silence_episodes` | an alert episode opens only after the cell meets the rule for 10 min, dated from the first crossing, and survives a dip under an hour (F-2026-10-05-05) |
| `check_missing_list` | the still-off-the-air list shows the last 7 days by default with a remembered show-all, states the total, and links callsign to station and cell to square; the server still returns every entry |
| `check_msg_links` | in the Messages tab, FROM/TO that look like a callsign lead to the station's last known position; bulletins, services and Telegram names stay text; an unknown call says so |
| `check_prop_floor_suspect` | propagation floor 250 km; a link from a position jump (>100 km at >1200 km/h) or a balloon is flagged and drawn but kept out of the gate baseline and the openings (F-2026-10-06-02) |
| `check_injected_gate` | a TCPIP* packet under another login is gated by `TCPIP/<login>`, counts as internet in the silence analysis and the gateway's answers; own-login, RF and T2 paths unchanged (F-2026-10-06-03) |
| `check_map_resize` | the map's own box is watched with a ResizeObserver that calls `invalidateSize()`: hiding the settings column or opening the lists above the map no longer leaves a strip without tiles (F-2026-10-07-01) |
| `check_stats_link` | the admin header's Stats button appears only when `/stats/` answers on the panel's own origin (HEAD, redirect not followed), never on the public view; the app has no `/stats` route or catch-all, so other installs keep it hidden |
| `check_amateur_content` | the model is told its answer may go out on amateur radio under other operators' licences, and what does not belong there; an operator's `system_prompt` adds to that rule and cannot remove it |
| `check_locator_roundtrip` | the web GUI's beacon locator, 4-10 characters, survives Save and reload: m2ll() gives the square's centre and latlon2m() reads the saved lat/lon back into the same square (runs the page's JS under node) |
| `check_decimal_degrees` | the beacon form reads decimal degrees as maps write them (comma or space, N/S/E/W, minus, degree sign) and not APRS text; minutes never reach 60 (runs the page's JS under node) |
| `check_live_apply` | a Save reaches the running agent: the beacon follows its file, live_apply rebuilds only changed extensions, carries their state, swaps the registry, closes the old ones, updates the running sections in place and names what needs Stop and Start; the AI gateway's provider follows; a replaced logger closes only its own handler |

---

## What is open, in order

### 1. F-23 — the gate anomalous fraction, now with a measured base rate
Promoted to the front because F-2026-08-25-03's correction (2026-08-26) turned
it from an idea into the only instrument that works.

The detector updates a gate's EMA baseline **before any validity test** — the
write is the first thing in the block, above `if dist < PROP_MIN_KM: return` —
and the only positional sanity it applies to a gate is a Null Island test. So a
gate in the wrong place teaches its own baseline from links measured to a
phantom position, its bar climbs, and real openings there stop being detectable.
That is the poisoned-baseline failure arriving through the gate rather than the
sender.

`position_corroboration` **does** check the gate — that part of the finding was
wrong — but it runs at export and grouping time, downstream of both the
detector and the baseline. And as a gate test it does not work: over 174 links
and 90 gates it caught 2, both Swedish callsigns reporting from Alicante, which
is a Swede on holiday and not a fault.

What separates the real cases, with no geography involved:

| signal | gates of 90 |
|---|---|
| prefix contradicts position | 2 (both false positives) |
| **every link flagged AND baseline under 20 samples** | **7** |

```
STN069-7     14 flags of 14 links   samples  6-19   max  333 km
STN070-1    10 flags of 10 links   samples 10-19   max 2044 km
STN071        8 flags of  8 links   samples  0- 7   max  388 km
```

The fraction alone is not enough — it also catches genuine consecutive openings
at mature gates (`STN067-10` at samples 5979–5980).

**Superseded the same day by F-2026-08-26-01, which is the better instrument.**
Do not widen the window as suggested above — it is unnecessary.
`meta.prop_gate_stats` persists `[samples, mean, var]` for all **8,422** gates,
so the population is 7,316 established rather than 90, and available instantly:

```
mean >= 1000 km AND sigma < 0.1 * mean   ->  13 gates
```

`STN074-2` carries 793 links at 1250.5 km ± 0.4 km; `STN073` 514 at 1694.9 km
with a sigma of exactly 0.0. No propagation produces that. Honest DX gates in
the same mean range have cv 0.1–0.5.

**And 25 of 7,316 established gates are permanently deaf** — their own bar has
climbed past the 5000 km ceiling, so no link can ever clear it. They stop
flagging silently and nothing reports it. `STN070-1` and `STN069-7` were watched
crossing over inside one window: flagging every link while young, flagging
nothing the moment they became established.

**F-22 still must not ship without this**, though the original reason was
overstated: a contradicted link is already dropped before the opening grouping
(F-2026-08-15-46), so a misplaced gate cannot manufacture an opening today. The
reason to keep the order is that grouping by receiving gate starts trusting
gates, and nothing yet measures whether a gate deserves it.

**✅ The reporting half shipped in v3.2.88.** `/api/prop` carries `deaf_gates`
and `deaf`; the evidence bundle's calibration block carries
`gates_that_can_no_longer_flag`. Live immediately after the deploy: ring empty,
**25 reported, 7 of them fixed-distance** — the startup rebuild works, which is
the case `check_deaf_gate`'s seventh assertion exists for. Detection is
unchanged.

**Two decisions remain, both the operator's:**

1. ~~**Refuse to build an opening on a gate with the fixed-distance
   signature.**~~ **Shipped in v3.2.89** — see F-2026-08-26-03. The test is on
   the link rather than the gate: excluded only when it sits on the gate's own
   repeated value, `|km − mean| ≤ max(3σ, 1% of mean)`, so a signature gate
   measuring something *different* still counts. Replayed against the live
   database: 246 stored openings, **3 no longer reported (1.2%)**, 6 links
   excluded. Excluded from the grouping only — the link stays on the map, the
   same treatment F-2026-08-15-46 gives a position-contradicting link.

   **The other half of `STN070-1` shipped in v3.2.90** — see F-2026-08-26-04.
   `PROP_GEOMETRY_MIN_SAMPLES = 5`, separate from `PROP_MIN_SAMPLES`, because
   "does this distance repeat" is a question about spread and converges far
   faster than "how far does this gate hear". Measured over 1,106 young gates:
   bar 5 catches 6 (0.54%), all under `cv` 0.006, two with sigma exactly zero;
   the nearest gate not caught sits at 0.10. `at_flag` carries
   `fixed_geometry` so the map stops drawing nineteen identical lines as
   nineteen discoveries.

   **It removes no additional stored openings** — still 3 of 246 — and that is
   stated rather than dressed up. Its value is prospective.

   **Item 1 is now closed.** What began as F-23 produced three shipped changes
   and two decisions; nothing on it is outstanding.
2. ~~**§D — reset a deaf gate's baseline, or only report it?**~~ **Answered
   2026-08-26: report only, and do not build a reset.** See F-2026-08-26-02.
   All 25 would flag their *average* link if reset — median 6.8× the floor —
   so a reset inverts the failure from silent-and-wrong to noisy-and-wrong,
   and noisy reaches the map and the notify channel. Every deaf gate sits at
   p98.96 or above of gate mean reach, where the median gate hears **20.6 km**;
   22 of the 45 gates with a mean past 1,000 km are already deaf. The deafness
   is an **accidental quarantine** holding close to the right set. Its fault is
   the mechanism, not the outcome — which is what decision 1 above addresses.

### 2. ~~F-22 — group openings by receiving gate~~ — MEASURED, NOT DOING IT
**Package B is closed.** F-09 and F-23 shipped in v3.2.91; F-22 was measured
on 2026-08-26 and declined. See F-2026-08-26-06.

180 links over 7.74 hours, the opening rule evaluated both ways: the gap where
gate grouping sees something the field rule misses is **2 links, 1.1%** — and
both were flagged by the 300 km floor alone, at a gate with 12 samples. The
opening loop already drops links whose gate is not established, so **the
additional openings gate grouping would produce is zero**, against 13 the
field rule found in the same ring.

The two filters compose: gate grouping only diverges where one gate's senders
lie far apart in different directions, which happens at young gates with
scattered distant traffic — exactly the links already excluded. The case F-22
wanted to catch and the case the detector already declines to trust are the
same case.

**And the gap is a grid artefact.** The two fields were `FF` and `GF`,
adjacent: the midpoints straddled a Maidenhead boundary rather than lying
1,600 km apart. If that is ever worth fixing the answer is neighbouring-field
grouping, not gate grouping, and it needs its own finding.

`context.at_this_gate` keeps reporting both groupings on every bundle, so this
can be revisited on a later window with `measure_f22.py` and no code change.

### 3. ~~The README's F-03 sentence~~ — CORRECTED 2026-08-26
Drafted, approved and applied. The propagation paragraph now says the
floor-only share **moves** — 76 % on 2026-08-15, 24 % on 2026-08-25 — and that
this is why the popup names the test rather than the page naming a number. The
companion 87 % figure was dropped rather than updated: measured once, and the
counterfactual needs `at_flag.gate_bar_km`, which is `null` for exactly the
floor-only population it describes.

Two omissions closed in the same edit: deaf gates (25 of 7,316) and the
fixed-geometry exclusion.

**The Silence Map row was corrected the same day.** Both exclusion forms are
named now, the ratio's change of units is stated with `ratio_callsigns` beside
it, and one wrong claim was removed: the row said the raw threshold result *"is
still what gets stored"*. It is not — `silence_history` has no `threshold_met`
column and stores only alerting cells, which is what made §D's sweep run
against the live registry instead.

**Two figures in that row were NOT re-measured** and both predate the v3.2.93
weather exclusion, which changed cell composition: *"23 of 36 cells"* (F-41)
and the *"under 35 %"* novelty threshold. Flagged rather than quietly left.

### 4. ~~§E — non-independent stations in a silence cell (F-25)~~ — CLOSED v3.2.94
**Before §D, not after it** — this file had the two the wrong way round until
2026-08-26, and the sentence "feeds §D; no point before it" left "it"
ambiguous. `NEXT.md`'s own heading settles it: *"E — new, and it feeds D"*.

The reporting half shipped in v3.2.25: cells carry `sites`,
`sites_colocated`, `independent_gates`, `self_gated` and `few_sites`.

**What is still open is one decision** — should the ratio count sites rather
than callsigns? Today `station_db.py:2282` reads

```
ratio = c["silent"] / c["baseline"]
```

and both ends count callsigns. Measured live on 2026-08-26, 20 cells:
**14 have `silent` != `sites`**, so the decision moves the ratio on most of
them. `HD53` reports 3 silent callsigns from **1 site**; `NK94` 6 from 3. Of
the three cells alerting at the time, `OM65` had 4 sites but
`independent_gates = 1` — four sites behind one path, which is F-25's original
EN03 case still live.

**✅ The check-first ran on 2026-08-26 and answered something bigger** — see
F-2026-08-26-07, shipped in v3.2.93. The `…SVR`/`…SVS` stations are **NWS
severe-weather broadcasts**, 557 of them, arriving as ordinary stations rather
than objects. They have no beacon cadence to fall silent against, so their
silence is fair weather reported as a regional outage. `EN03`, the cell F-25
was written from, was six expired warnings from three weather offices — the
"two pairs a hundred metres apart" are each office's SVR and SVS sharing one
position. Excluded now, matched on the `NWS-WARN` addressee.

That removed **3,640 cell-snapshots from having 3+ silent stations** (16.6% of
all of them), which is why it had to land before §D.

**✅ The denominator decision was made in v3.2.94** — see F-2026-08-26-08.
Both ends of the ratio count operators now, matching `few_sites`, which had
qualified alerts that way since v3.2.25 while the ratio beside it still
divided callsigns by callsigns. Re-measured on the cleaned population: 44.3%
of 20,423 cell-snapshots hold more callsigns than operators, and on those the
silent count falls 5.96 → 4.24.

It is not a discount — live the day it shipped, ratios moved **down 4, up 7,
unchanged 6**. `ML88` went 0.80 → 1.00 because both operators in it were
silent. And it changed **no alert**: `threshold_met` 17 → 17, `alert` 2 → 2.
What it bought is that `min_ratio` can now be calibrated against the unit the
alert is actually qualified on.

**§E is closed.**

### 5. ~~§D — silence threshold calibration~~ — MEASURED, LEAVE THEM ALONE
Answered 2026-08-26, see F-2026-08-26-09. No code change, and the reason is
worth more than the verdict.

**F-04's premise was wrong first.** `silence_history` stores only alerting
cells — all 21,786 rows carry `alert = True` — so fourteen days of it cannot
say what the thresholds rejected. Measured against the live registry instead:
204,678 stations, 2,125 candidate cells, `silence_cells()` swept directly
since it takes both thresholds as parameters.

**`min_ratio = 0.5` sits on a quantisation spike.** 53 of the 66 cells at
exactly 0.50 are one operator of two, because `1/2` and `2/4` both land there
while 0.60 needs exactly `3/5`. Moving to 0.51 costs 44% of alerts and 0.51
through 0.60 are identical — it is a switch, not a dial.

**The fragility is benign.** The four alerts a move to 0.51 removes are `3/6`,
`6/12`, `3/6`, `7/14` — half of a populated cell. The 53 weak ones never reach
an alert: `min_silent = 3` or `few_sites` stops them first.

**Carry this forward.** The three gates are coupled. `min_ratio = 0.5` is safe
only because `min_silent = 3` and `few_sites` hold back the mass sitting on
it. **Do not change one of the three without re-running the sweep** — a
loosened `min_silent` releases 53 single-operator cells through a threshold
that looks untouched.

### 6. Hazard correlation — MEASURED 2026-09-15: above chance, too few episodes to decide
**Re-measured 2026-11-01 by episode over 33 days from the nightly backups: 13 of 130 against 4-7 in shifted controls; shown as a candidate since v3.3.3 (F-2026-11-01-02).** The rest of this section is the history.

**Result, and a correction to the query below.** `silence_history` stores only
alerting snapshots, so `alert = 1` selects every row and gives no base rate.
Restricted to the 17 cells that also broadcast hazards: 57 of 693 snapshots
(8.2 %) had a warning in the same cell within 2 h, against 1.3-3.9 % for the
same windows shifted by 24 h and 72 h. The 57 are six episodes in five cells.
History retention is 14 days, so the table will not ripen further by waiting.
Details and the choice this leaves: AUDIT-2026-09-15 §4a.

The table shipped in v3.2.96 and is filling. **Its first four rows carried no
cell** and were therefore unjoinable — an NWS warning is a message and has no
coordinates; the position had to come from the station record. Fixed in
v3.2.97 (F-2026-08-26-11). Those four rows cannot be repaired and age out with
the retention window; **the fourteen days start from v3.2.97, not v3.2.96.** **Nothing reads it and no
detection depends on it** — that is deliberate, so the collection costs
nothing if the answer turns out to be no.

**Why the wait.** The spatial gate was measured on 2026-08-26 and passed: 45
cells hold both a hazard broadcaster and a silence record, 24.2 % of silence
snapshots sit in a field that carries hazards, and `EN03` (F-25's founding
cell) and `DM94` (the cell that stopped alerting at v3.2.93) are both among
them. The **temporal** gate could not be tested at all: an NWS callsign is
reused for every product from that office, so the registry holds one timestamp
and no history. Fourteen days of `hazard_history` is what makes it answerable.

**24.2 % is a ceiling, not a hit rate.** Do not quote it as one — see
F-2026-08-26-10.

**The measurement, when the table is ripe.** For each alerting silence
snapshot, was a warning active in the same cell within a window of its
`since`? Both tables carry `cell` and `ts`:

```sql
SELECT COUNT(*) FROM silence_history s
  JOIN hazard_history h ON h.cell = s.cell
 WHERE s.alert = 1 AND ABS(h.ts - s.ts) < 7200;
```

against `SELECT COUNT(*) FROM silence_history WHERE alert = 1` for the base
rate. If the share is near zero the idea dies having cost one table; if it is
not, `cause` can carry the warning the way it already carries a quake.

**Coverage is US-only** (FIPS), 12 of 72 silence fields. Describe it the way
the Turkey Repeaters DB is described, not as a general capability.

### 7. ~~§I — per-gate range mapping~~ — MEASURED AND CLOSED 2026-08-26
The operator's own objection, raised before any code and then confirmed by the
data: beacons enter the internet through the same gate every time and igates
are few, so a reach map would be spokes rather than a disc. See
F-2026-08-26-12.

Of 33,101 named gates only 13,157 have a position, so 60 % cannot even be a
centre. Of the 8,839 left after dropping backbone servers and spans beyond
800 km, **56.9 % cover a single 30° sector and 77.3 % cover two or fewer**.
Gates that could carry an honest map — ≥6 sectors and ≥20 stations — number
**57**, or 0.6 %, and cluster in three well-instrumented LoRa regions.

`last_gate` attribution UNDERSTATES coverage, so the bias favoured §I and it
still failed.

**Nothing was lost.** §I's RX half already exists as a scalar:
`prop_gate_stats` carries what each gate normally hears and the detector has
judged against it since v3.2.34. What the data cannot support is *direction*.

### Closed since the last handoff
- **v3.2.87 verified on the live feed**, 2026-08-26 06:22, 7.4 h after the
  deploy: `sample: 12 of 173 links, 6 of them from pairs that repeat` →
  `0 problems`. Six repeat-pair links means the `ts` assertion actually ran;
  the same code before the fix produced 6 failures out of 12. Note the bar
  stated in the previous handoff — "12 of them from pairs that repeat" — was
  over-specified: hot links are sampled first, so 6 is simply all the pool
  held. The real bar is *some* repeat-pairs sampled **and** 0 problems.
- **F-03 answered again** (F-2026-08-25-04). The split flipped from 24/76 to
  76/24 as baselines matured. The 87% noise figure is untouched — the
  counterfactual needs `at_flag.gate_bar_km`, which is `null` for exactly the
  population it applies to.
- **F-2026-08-22-01 measured, and it is small.** Only 2 of 152 established
  gates have an own bar under 10 km; none under 1 km. The feared
  "established by count, bar still meaningless" case is rare on live data.
  Deprioritise unless it grows.
- **The floor is not manufacturing flags.** Of 200 links, 73 were floor-decided
  on gates whose own bar runs to a median of 177 km and a max of 293 km — all
  under 300, so those links would have cleared the gate's own standard too.
  There the floor is the stricter test.

### Not scheduled
- `active.ai` badge is done (§F, v3.2.78)
- §C is fully struck through
- MaxMind GeoLite2 key would add a country breakdown to `/stats`; nobody asked
- `/stats/` had no link anywhere until v3.2.157 (git history and the landing page's
  backups searched 2026-10-07); it was reached by bookmark, which read as "deleted".
  The admin header now shows a Stats button where the report exists.

---

## Verification still owed

**How much of the live anomaly list carries `fixed_geometry`.** **Answered 2026-09-15: 0 of 200.** Not
takeable at deploy time — the ring held 6 links fifteen minutes after
v3.2.90 went out, and a percentage from that would be the
F-2026-08-25-02 trap with the paint still wet. Run once the ring has
refilled (~32 links an hour):

```
curl -s http://127.0.0.1:8080/api/prop | python3 -c "import sys,json; d=json.load(sys.stdin); ls=d['links']; n=sum(1 for l in ls if (l.get('at_flag') or {}).get('fixed_geometry')); print(n, 'of', len(ls))"
```

---

## Open question, deliberately not decided

**~~A poisoned gate baseline is not repaired by fixing the parser.~~ Answered
2026-08-26 — see F-2026-08-26-01.** STN062 healed on its own: mean 96.8 km,
sigma 37.1 km, own bar 290.5 km, back under the floor after ~1,900 samples of
EMA decay. **No reset should be written.** What does *not* heal is a gate whose
own position is wrong, because the error is systematic — `STN064-10` sits at
mean 4979.4 km with a sigma of 4.7 km and can never flag again. The §D question
that remains is narrower: whether the 25 permanently-deaf gates should be reset
or merely reported.

**Should `check_prop_bundle` fail when it cannot exercise the `ts` assertion?**
Today it reports the condition and exits 0. Making it fatal is the complete fix
and would turn the hour after every deploy red, which trains a reader to ignore
the colour. Alert fatigue against a silent hole — the operator's call, recorded
in F-2026-08-25-02 rather than settled inside someone else's fix.

---

## Traps this project has already paid for

Each of these cost real time. They are in `FINDINGS.md` in full; this is the
short form.

**A hidden browser measures nothing about layout.** With Claude's window
minimised, the desktop app's own browser draws no frames: no
`requestAnimationFrame`, no ResizeObserver callback. On 2026-10-07 it gave
the same wrong map width for the fixed and the unfixed page. Test layout in
headless Edge over the DevTools protocol (`--headless=new
--remote-debugging-port`), which renders without a window - and kill its
process tree afterwards: `terminate()` on the launcher left ~80 `msedge.exe`
holding the debug port (F-2026-10-07-01).

**Root-level `test_*.py` are not tests.** `test_twitter.py` reads the live
keys in the local `aprsconfig.toml`, logs in as @ta3hx_radio and posts a
real tweet. It was run blind on 2026-10-04 to check the tweepy change; the
tweet did not go out, by luck (credits depleted). Only `tools/check_*.py`
are offline. Read a script before running it.

**A spread of silence onsets is not independence.** One mains failure stops
unprotected stations at once and UPS-, battery- and solar-backed ones
minutes to hours later. A gate on the spread was proposed on 2026-10-05 and
withdrawn the same day (F-2026-10-05-03, corrected); the operator had
reasoned it through in an earlier session that left no written trace. Grep
FINDINGS for the algorithm before proposing a change to it, and when the
operator recalls a past decision, look for it before arguing.

**A check can go green by being asked an easy question.** `check_prop_bundle`
exited 0 on 2026-08-22 and 1 on 2026-08-25 with no detector code changing
between them — the sample decided it. Measured side by side on one process in
one minute: 0 problems by first-N sampling, 6 by repeat-pair-first. A green
that is wrong costs more than a red that is noisy, because it closes the
question.

**Read how a number was produced before reading it as a finding.** "43 problems
/ 12 links" held for days because `--max 12` capped the sample — the pool was 33
one night and 93 the next. Same shape as the bundle artefact trap.

**A check can plant the input it should have demanded.**
`check_hazard_record` asserted that rows carry a Maidenhead cell, and passed,
because the fixture set `r["lat"], r["lon"]` by hand first — testing the
arithmetic and never the supply. The first four live rows had no position at
all. Written the same day as the trap below, by the same hand.

**A check that returns green having examined nothing is the same defect class
as the bug it hunts.** `check_prop_bundle` would have passed by reading an
empty ring after a deploy restart. An empty run is now a failure.

**Prove a new check fails before trusting that it passes.** `check_prop_ts` was
run against the reverted code first: 39 problems from the ring logic, 1 from
the stored-event door. A check that has only been seen to pass has not been
seen to work.

**Ask the server.** Three rounds of client-side guessing lost to one read of
the Apache log. The journal is now usable again for this — the packet feed no
longer floods it (v3.2.80) — but note it holds ~16 hours of history from before
that fix, and everything older is gone.

**Where an answer must contain something a model drops, or must not contain
something it invents, the code decides.** Distance, age and position are
template fields; a callsign sign-off is stripped after the fact. Three findings
say this. Do not re-argue it in the prompt.

**A validity rule enforced at one entrance is not enforced.** The parser and
`load_sqlite` are both doors. So are `_emit` and `feed`. So was the daily
quota, which guarded free answers as if they cost money. So were the ring and
the stored-event path in `get_prop_evidence` (v3.2.87).

**Never edit a source file with PowerShell `Get-Content` / `Set-Content`.**
That pair uses the console's default codepage, not UTF-8. Used once on
`config.py` for a one-line version bump it added a BOM and turned 13 lines of
box-drawing and em-dashes into mojibake — in the file whose own comment
records a mangled encoding writing over a real bot token. `check_unreachable`
caught it, because a BOM makes the file unparseable, which is the guard rail
earning its place on a fault nobody was hunting. Use the editor, or `git
checkout --` to undo.

**Edit prose with the editor, not with a shell one-liner.** Writing
`GitHub.cli_*\bin\` through a heredoc put a literal 0x08 byte in `HANDOFF.md`.
Worse was the repair: a PowerShell attempt whose `AddRange` calls failed while
`WriteAllBytes` ran anyway **truncated the file to two bytes**. It came back
from git because it had been committed; the uncommitted section did not. Three
separate attempts to fix one invisible byte, and the tool that had no shell in
the path fixed it first time.

**Read a backup with `immutable=1`, not only `mode=ro`.** The nightly backups are WAL-mode files, and a read-only open of one still creates `-wal` and `-shm` beside it in `/var/backups/aprs-agent`. Found and removed 2026-09-27; `?mode=ro&immutable=1` leaves nothing. The 266 gateway rows the row cap had evicted were restored that day from the 2026-09-24 backup, after a snapshot kept as `aprs_stations-pre-restore-20260927.db` (F-2026-09-27-01).

**Write patch scripts to a file, not through a heredoc.** Backslash levels get
eaten; `\b` has arrived as a literal backspace more than once and the regex
then silently matches nothing while the script reports success.

**Chain with `&&`.** A doc-writing script failed, the chain continued, and a
tag shipped without the finding it claimed to carry.

**Assert after writing.** `str.replace` returns silently when it matches
nothing, and indentation differs between call sites that look identical.

---

## House rules

- No personal data in code, config defaults, or check fixtures — anonymised
  callsigns (`TA1ABC`, `YM1ABC`). Real callsigns are fine in `FINDINGS.md`,
  which is a record of what actually happened.
- Credits in `LICENSE` and code comments only. Nowhere else in code or UI.
- The service operator's identity belongs on the website, not in
  `README`/`HELP`/the repo — those reach other operators.
- English UI by default; ask about Turkish each time.
- Anything product-facing — naming, versions, credits, public text — gets a
  **draft** first. Do not implement and publish in one step.
- Anything that walks the whole registry goes off the event loop.
