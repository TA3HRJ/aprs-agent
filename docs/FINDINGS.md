# Findings log

A running record of what the software got wrong, how it was found, and what it
earned. Kept because the same lesson arrived twice from different directions
before anyone wrote it down.

Entries are appended, never rewritten. A finding that turns out to be mistaken
gets a correction line, not a deletion — see F-2026-08-12-07 for why.

Other stations are not named. Callsigns other than this project's own appear
as `STNnnn` pseudonyms, one per base callsign with the SSID kept, so that
"several SSIDs of one station" still reads as such (replaced 2026-10-19). New
entries follow the same rule. Public services cited as sources keep their
names.

---

## How a finding gets made

Most of these came from one method, which is worth stating because it works
better than reading the code:

1. Export the evidence bundle for something interesting — a silence cell, a
   propagation link — using the ⬇ / 📋 actions on its popup.
2. Paste it into an AI that has never seen this project.
3. Read the answer looking for **one** thing: where did it go wrong?
4. Ask the only question that matters:

   > Is this the model's fault, or the file's fault?

A model that reasons badly from good data is the model's problem, and there is
nothing to do. A model that invents something because the file did not tell it
is **the file's problem**, and that is a product improvement waiting to be
written down.

Two refinements learned the hard way:

- **Vary the model, and prefer one that is not related to the model that wrote
  `assessment.note`.** DeepSeek read a note written by deepseek-v4-flash and
  repeated its unverified claim. Gemini, unrelated, invented its own errors
  instead of inheriting ours — less flattering, more informative.
- **Run it blind first.** Delete the `assessment` block before pasting, so the
  model reaches its own conclusion before seeing ours. Then show it the note
  and see whether it moves. If it moves toward a note that was wrong, the note
  is anchoring readers rather than informing them, and you have just measured
  the damage. On a silence bundle `cell.cause` is a second, quieter conclusion
  — blank that too for a strict blind pass. Keep `detection`: parameters are
  not conclusions.

### What a good reading looks like

The third test (ChatGPT, F-09) invented nothing, did the threshold arithmetic
by hand, noticed that a σ of 285 km against a mean of 66 km makes a baseline
incoherent rather than merely unestablished, and put its confidence on a
*negative* claim — 97% that this was **not** demonstrably an opening.

Compare the second test, which put 73% on a *positive* claim and manufactured
the support for it. The difference is not intelligence, it is which direction
the confidence points when the evidence is thin. A reading that gets more
certain as the data gets thinner is the signature to watch for, in any model
and in any of us.

Note also that a clean reading still produced two findings. It did not find a
mistake; it found the questions the file could not answer, which is the more
useful failure.

---

## Open

> **F-01, F-11, F-13 and F-14a closed in v3.2.12** — package A of
> [NEXT.md](NEXT.md). They are left here rather than moved to Closed, because
> the reasoning across the four is what made the order obvious and it reads
> better together. Live afterwards: two cells took the new `shared_gate` cause,
> both gated by T2 backbone servers, which never appear as stations and so can
> never be confirmed silent. Both would previously have alerted as regional
> outages.

### F-2026-08-12-01 — the AI note asserts simultaneity it never checked  ✅ v3.2.12
**Source:** DeepSeek, silence cell JN28 (France) · **Verdict:** our fault

The generated note read *"Multiple igates and a digi went silent
**simultaneously**, suggesting a regional infrastructure or power outage."* The
per-station figures in the same bundle:

| station | silent for |
|---|---|
| STN001-13 | 42 min |
| STN002-R | 3.4 h |
| STN002-B | 3.4 h |
| STN003-9 | 4.2 h |
| STN004 | 11.4 h |

A power cut produces near-simultaneous onset. A spread from 42 minutes to 11
hours is the opposite signature. DeepSeek repeated "aynı anda" in its headline
while printing that table itself — it anchored on our word instead of its own
arithmetic.

**Earns:** the note should state the measured spread instead of claiming
simultaneity, and the spread belongs in the bundle as its own field
(`onset_spread_s`, or earliest/latest onset) so no reader can miss it.

### F-2026-08-12-02 — an unestablished gate baseline invites the opposite reading
**Source:** DeepSeek, propagation link STN005-10 → STN006-2 · **Verdict:** our fault

The bundle reported `samples: 4, established: false, mean_km: 924.7,
sigma_km: 127.6`. DeepSeek reasoned from the mean anyway and concluded the gate
was built for long distances, so 701 km was normal for it — and raised its
confidence on that basis.

Both halves are wrong. With EMA alpha 0.05, four samples leave the mean
essentially at the first distance ever seen; it is not an average range. And if
701 km really were normal for that gate, that argues the link is *un*remarkable
— the opposite of what it was used for. The link was flagged precisely because
the gate has no usable baseline, so the absolute floor decided alone.

**Earns:** when `established` is false, say plainly that mean and sigma are not
meaningful yet and that the absolute floor made the decision. Handing over
numbers with only a quiet flag beside them is an invitation to misread.

**Addendum — `established: true` is misleading too.** A later reading
(STN007-9, gate at 5 samples, mean 2041.6 km) makes the arithmetic plain: the
EMA is seeded with the first distance ever seen and moves at alpha 0.05, so
after five samples the "mean" is still essentially that first packet. Alpha
0.05 needs roughly 20 samples to travel two thirds of the way to a new level
and about 60 to settle — while `gate_min_samples` is **20**.

So a gate crosses into `established: true` at exactly the point its mean is
only two thirds of the way to being a mean. The flag reads as "this baseline
can be trusted" and the number underneath is still dominated by early
observations. That is the same defect as the unestablished case wearing a
reassuring label, and it compounds F-21: an early outlier both inflates σ and
persists in the mean long after the gate is declared established.

Whatever replaces the statistic should have its convergence and its
"established" threshold agree with each other.

### F-2026-08-13-15 — the copy button fails because the event loop is blocked, not because of the clipboard
**Source:** operator, propagation and silence popups on the live map · **Verdict:** our fault
**Closed: v3.2.10.** `silence_cells()` now runs in an executor behind a shared
cache whose window scales with the measured build, and the bundle is fetched
when the popup opens so the click never waits on the network. Measured on the
live server afterwards: ten calls through Apache, worst 1.3 s, most about
0.15 s, **none over two seconds**; `/api/silence` went from stalling the loop
for roughly half a second to 0.10–0.13 s. Items 1 and 2 below are done; item 3,
feedback inside the button, is not.

The button appeared to do nothing and show nothing. Both halves were wrong
diagnoses of mine; the Apache access log settled it.

**The requests arrive and succeed:**

```
23:39:13  GET /api/silence/evidence?cell=OM73   200  5256 bytes
23:39:57  GET /api/silence/evidence?cell=OM73   200  5257 bytes
23:40:26  seven identical requests in one second, all 200
```

Seven clicks in a second is an operator pressing a button that is not
answering. The data reached the browser every time.

**But the endpoint is intermittently very slow.** Three consecutive calls
through Apache:

```
attempt 1: HTTP 000, timed out at 40 s
attempt 2: HTTP 200, 6.2 s
attempt 3: HTTP 200, 0.6 s
```

**Why.** `silence_cells()` costs **0.3–0.9 s** on the live registry — measured
at 165,730 stations producing 2,146 cells — and it is called **synchronously on
the event loop** in three places:

| line | caller |
|---|---|
| 685 | the monitor loop |
| 1823 | `/api/silence` — the map's regular poll |
| 1887 | `/api/silence/evidence` — the export |

So every map poll stops the loop for about half a second. Add `/api/stations`
at 1.3 MB (four times in one second in the same log) and `/api/prop`, and the
loop saturates. Individual requests then take seconds, or hang.

**This is v3.1.2 repeating.** That release fixed `/api/stations` with a cache
and an executor and left `silence_cells()` synchronous; v3.2.0 then copied the
synchronous call into the evidence endpoint.

**And that is what breaks the clipboard.** Chrome closes the user-activation
window if the promise handed to `clipboard.write` resolves too late. A fetch
that takes six seconds loses it, the `writeText` fallback loses it for the same
reason, and all that survives is a failure message at the very bottom of the
page — measured at 400+ px below the popup, dark on dark, for 2.2 seconds. The
operator twice reported seeing no warning and was right in every way that matters.

**Fix, in order:**

1. **Move `silence_cells()` off the event loop and behind a short shared
   cache.** The map poll and the export compute the identical thing seconds
   apart. Same treatment `/api/stations` got in v3.1.2, adaptive window
   included. This is the actual defect and it degrades the map, the station
   list and everything else that shares the loop.
2. **Fetch the bundle when the popup opens**, so the click writes data already
   in hand and depends on no network at all.
3. **Move the feedback into the button** — "Copying…" then "Copied ✓" or the
   failure, where the eye already is. No message at the other end of the page
   can be relied on.

**Method note:** three rounds of this were diagnosed from the client side, and
all three were wrong. The access log answered it in one read. When a browser
symptom resists explanation, ask the server what it saw.

> **F-34, F-35 and F-36 are one chain, found in one sitting.** The operator
> reported two symptoms: that copying still failed and that the American stations were still shown in Mongolia. The second was already F-33, and is verified
> below. The first had nothing to do with the clipboard, and nothing to do with
> any of the three hypotheses NEXT.md was still carrying about the endpoint's
> speed. The feed had been deaf for twelve minutes, and every layer above it
> reported that as *nothing is silent anywhere*.

### F-2026-08-15-46 — F-03 answered, on a population that could finally accumulate
**Source:** the re-measurement F-43 said was impossible until baselines persisted · **Verdict:** measurement

Gate baselines survive a restart since v3.2.34. Twenty hours later **2,373 of
4,401 persisted gates (53.9%) have crossed the 20 samples** their own threshold
requires, the largest at 864. Before persistence that count was zero, always,
because every release reset it. F-03 could not be asked; now it can.

**Sample:** 200 live anomalous links, every one carrying its flag-time baseline
(F-16), against 169,335 measured links and 5,272 gates with baselines.

| | |
|---|---|
| flagged by the gate's **own** threshold (established) | **48 (24%)** |
| flagged by the **300 km floor alone** (young gate) | **152 (76%)** |

**The established 48 are real outliers by construction** — min 3.1×, median
6.7×, max 255.3× their own gate's figure.

**Of the 152 young-gate flags, 20 (13%) would still clear 3× if their gate were
established. 132 (87%) would not.** So the absolute-floor branch is 87% noise,
and it accounts for 66% of everything the detector flags.

**The earlier figure was 86%, and it was right by accident.** F-43 recorded that
measurement as invalid because every gate was young — and it was invalid, as a
statement about the detector. What it actually measured, the noise rate *within*
young gates, survives almost unchanged. The conclusion drawn from it — "the
detector is 86% noise" — was wrong then and is wrong now: a quarter of flags come
from gates held to their own standard.

### Crossed with position corroboration, which changes what the tail means

| | both consistent | contradicted |
|---|---|---|
| established-gate flags (48) | 62% | **17%** |
| young-gate flags (152) | 89% | **2%** |

**The strongest anomalies are eight times more likely to carry a position that
contradicts its own callsign.** That is the shape you would expect if wrong
positions manufacture large apparent distances, and it puts a number on it.

Five of the ten most extreme ratios are `contradicted`.

**One station accounts for four of them.** `STN008-9`, a German callsign,
reported **57.97 N, 37.08 E** — near Tver, Russia — at flag time, and produced
four ~1,900 km links to three Bavarian gates 23 km apart from each other. The
registry now holds it in Bavaria and consistent. A station does not move 1,900
km between beacons.

**Getting there took three attempts and two of them were wrong**, which is worth
recording:

1. The cross-tab said `contradicted`, so I wrote that the sender had a bad
   position — true, but unsupported at that point.
2. I checked the registry, found `STN008-9` consistent in Bavaria, and concluded
   the *gates* were at fault. Wrong.
3. Only the link's own stored coordinates settled it. The registry has moved on;
   the link kept what was true when the flag was raised.

That is F-16 justifying itself a second time. Without flag-time coordinates on
the link this station would have looked innocent and its four anomalies
unexplainable.

**Acted on, v3.2.45 and v3.2.46**, both the operator's choice:

- Floor-only links are drawn as the weaker claim they are — faint, thin, with a
  legend line and a popup that says which test judged them. Detection unchanged.
- Links whose own position contradicts their own callsign are dropped **before**
  the opening grouping, because the group is the midpoint of the two positions:
  a wrong position does not weaken the evidence, it files the link in a field
  neither station has ever been in. Only a positive contradiction removes a
  link; `unknown` stays, or a thin patch in the prefix table would silence real
  openings.

Tested against the case above: `STN008-9` reporting from Russia no longer
combines with an honest second sender to manufacture an opening, and the
exclusion is logged with its reason. Two honest senders still produce one; an
unrecognised prefix still produces one.

### F-2026-08-15-45 — the corroboration field found a fault on its first run
**Source:** verifying F-44 against live links · **Verdict:** our fault · **Open, small**

The first live batch of `position_corroboration` returned one `contradicted`:
`STN009-6`, an Austrian callsign for Vorarlberg, reporting from **50.88 N,
12.13 E** — Saxony, 360 km north. The Austria box was checked first and is
correct; the position really is in Germany.

The record explains itself:

```
comment: {'source': 'STN010', 'destination': 'STN009-6', 'path': ['AP...
```

A third-party packet. `STN010` is the station that actually holds that
position, and it was filed under the outer callsign.

**Scale, measured before calling it urgent:** 172,301 stations carry a comment,
85 of those carry a parsed dict rather than an info field, and 59 of the 85 have
an inner `source` that differs from the callsign it was stored under. Thirty
records in a hundred thousand — real, and not an emergency.

```
STN011    <- STN012-7      STN013-10  <- STN014
STN009-6  <- STN010        STN015    <- STN016-1
STN017-10  <- STN018-11      STN019-11  <- STN020-10
```

**The point worth keeping is not the bug.** It is that a field built to answer
one question — is this RF path real — surfaced a different fault nobody was
looking for, on its first pass over live data, because it was the first thing
to ask whether a position and a callsign agreed. Every one of these 59 records
has been quietly wrong for as long as the registry has existed.

### F-2026-08-15-44 — the third question had no evidence, and that was the file's fault
**Source:** six outside readings agreeing on the same non-answer · **Verdict:** our fault · **Closed: v3.2.44**

Six readings of propagation bundles were asked whether the RF path was
physically real. All six said the same thing at about the same confidence:
unverified, ~95%, because both coordinates are self-reported and nothing
corroborates them.

That answer is correct. It is also the file's fault: the one independent fact
available was never offered. A callsign prefix is allocated by country, and a
station's own transmitted position either falls inside that allocation or does
not.

`position_corroboration` now states it for both ends, and states the two
directions **differently**, because they are not symmetric:

| | |
|---|---|
| consistent | weak. It rules out coordinates invented at random. It does not rule out an error inside the right country, which is most errors |
| inconsistent | ambiguous. A wrong position and an operator transmitting away from home look identical from here |
| `0,0` | not ambiguous at all — an unset GPS, and any distance computed from it is meaningless |

**The first version of this was wrong and measuring caught it.** Applied to
147,307 positioned stations it reported **18% of the world as misplaced**. The
cause: it treated any identifier starting with a known prefix as a callsign, so
`TABOR`, `TAPIOLA` and `TAOSKI` were judged as Turkish stations. They are APRS
object names.

With a callsign-shape filter first — 1-2 characters, a digit, 1-4 letters — the
numbers become believable:

| | |
|---|---|
| positioned stations | 147,307 |
| actually callsign-shaped | 94,354 (64%) |
| the table recognises | 91,137 (96.6% of those) |
| consistent | 85,820 (94.2%) |
| **inconsistent** | **5,317 (5.8%)** |

A believable population of errors and travellers, and spot checks inside it
found two stations at exactly `0,0` and several at round-number defaults.

**Rule, and it is the same one as F-33:** before judging an identifier, check
it is the kind of thing you think it is. Two thirds of what this registry calls
a "callsign" is not one.

### F-2026-08-15-43 — I measured the detector and reported my own deploy cadence
**Source:** six outside readings, then the arithmetic that should have come first · **Verdict:** my error, and a real defect underneath it

Hours after reporting it, this correction matters more than the finding it
corrects.

**What I claimed.** That the propagation detector's absolute-floor branch is
78–86 % noise: of 83 flagged links, all came from gates below the 20-sample
threshold, 86 % would have fallen below an established gate's bar, 78 % did not
reach twice their own gate's figure.

**The measurements are right. The conclusion drawn from them is not.**

```
gate sample counts, 3.5 minutes after a restart
   1 sample : 10 gates
   2 samples:  8 gates
   3 samples:  1 gate
   highest  :  3        required: 20        gates at 20: 0
```

`_gate_stats` is **memory only** — nothing writes it to disk, nothing reads it
back. Every restart wipes every gate baseline. **I deployed eight times on
2026-08-14.** So gates were not young because the feed is young; they were
young because I kept resetting them, and then I measured the result and blamed
the detector.

**The real defect is larger than the one I reported.** If baselines never
survive a restart, and the service restarts on every release and is checked
hourly by the updater, then `PROP_MIN_SAMPLES = 20` may almost never engage in
production. The detector would be running permanently in floor-only mode — not
because the rule is wrong, but because the state it needs cannot accumulate.
Station records, cadence history and lifetime uptime all persist. Gate
baselines, the input to every propagation judgement, do not.

**The demonstration, unintentionally exact.** The same link, `STN021-3 →
STN022-4`, exported an hour apart:

| | samples | ema_km | ratio | would flag if established |
|---|---|---|---|---|
| before my deploys | 2 | 55.7 | **11.88×** | **yes** |
| after | 1 | 661.7 | **1.00×** | no |

Two confident, opposite readings of the same physical link. Both correct about
the file they were handed. The file changed because I restarted the process,
and the second baseline was re-seeded by the very link being judged.

**Rule:** before concluding anything from a distribution, check how long the
process producing it has been running. Uptime is a variable in every in-memory
statistic, and it was under my own control the whole time.

### F-2026-08-15-42 — five readings, one sentence, seventeen times the evidence
**Source:** operator, running the export-and-read method five times · **Verdict:** our fault · **Closed: v3.2.33**

Five propagation bundles went to an outside model. All five came back with the
same sentence at the same confidence: *"detector-anomalous, but a true
gate-specific anomaly is not established"*, 95 %.

One of those links was **0.69×** its own gate's figure — shorter than what the
gate normally hears. Another was **11.88×**, among the strongest outliers on
the feed. A seventeen-fold spread in the underlying evidence moved the verdict
not at all.

Both numbers were in the file. They were never in the same sentence, and
`established: false` did the rest: every reader took it as *nothing is known*
and stopped there. Four of four, then five of five, declined to divide one
number by the other.

**If a fact requires the reader to do arithmetic, it will not be read.** That
is the finding, and it is not about models — it is what a bundle is for.

`vs_gate_baseline` now states the relation outright: the ratio, the threshold
an established gate would face, and whether this link clears it.

**Confirmed by the sixth reading**, same model, same link, new field: the
verdict flipped to *"No, in the substantive gate-relative sense"*, with the
model noting the new evidence had materially changed its interpretation. The
prediction was made before the export and held.

**And F-24's cost, now visible.** Removing `mean_km` and `sigma_km` stopped
readers over-trusting a young baseline; it started them treating it as no
evidence at all. Weak evidence is not no evidence, and the caveat says so now.

> **F-38 through F-41 are one evening, and F-38 is the spine of it.** Three
> symptoms had been chased separately for weeks — a copy button that failed, a
> page that "died" and would not refresh, and an endpoint with an unexplained
> slow tail. They were the same fault. The operator said so before I measured
> it: that load rarely spiked while the copy failed almost every time, which is a statement that server load is not the variable. It was
> right, and I went on measuring load for another hour.

### F-2026-08-14-41 — a backbone server is not a gate
**Source:** operator, looking at the map, asking whether the red and grey boxes sitting side by side over China was a coincidence · **Verdict:** our fault · **Closed: v3.2.31**

It is not a coincidence, and the test that settles it is cells per station
rather than cells.

| | stations | share | cells | share | over-represented |
|---|---|---|---|---|---|
| **China** | 10,427 | 6.1 % | **27** | **77.1 %** | **12.7×** |
| United States | 36,472 | 21.3 % | 1 | 2.9 % | 0.1× |
| everywhere else | 97,458 | 56.8 % | 5 | 14.3 % | 0.3× |

Density would put that last column at 1.0. So the question becomes what those
cells have in common, and the gate list answers it in one line:

```
T2HK 39 · T2YANTAI 30 · T2CS 23 · T2FZ 22 · T2NANJING 14 · T2JKTP 6 · T2TAIWAN 5
```

Every one an APRS-IS core server. Not one local igate among 27 cells.

**A station gated by `T2HK` was never heard by anybody's igate** — it opened its
own internet connection to the backbone, which is what a phone app or a
connected tracker does. Its silence is an internet or app dropout. All 27 cells
read `cause: outage`, a claim about a region's power and radio infrastructure,
with nothing whatever under it.

**And the detector could not see this, because the rotating pool disguised it.**
`rotate.aprs2.net` hands out a different T2 server on each reconnect, so four
internet clients in one grid name four different gates. `independent_gates`
averaged 4.2 on these cells. Four names, one backbone, zero independent
observations. `shared_gate` never fired because it looks for *one* gate.

**Fixed:** backbone gates (`T2*`) and self-gated stations are counted apart from
real ones; a cell with no independent local gate takes cause `backbone`, its own
colour, and no alert. Live: **23 of 36 cells reclassified, alerting 20 → 8**, and
every one of the 8 survivors has `independent_gates > 0`.

Two of the reclassified cells (`OL14`, `OL05`) fell out on **self-gating**
rather than backbone — Chinese Pi-Star hotspots, the same shape as NM58 half a
world away. The rule written that morning for F-25 caught them without being
aimed at them.

**This is F-25 one level up.** After "a callsign is not a witness", "a backbone
server is not a gate". Worth asking what the next level is.

### F-2026-08-14-40 — the service worker served old code, and no reload could escape it
**Source:** operator, reporting that a reload still showed 3.2.27 · **Verdict:** our fault · **Closed: v3.2.30**

The shell handler raced the network against a six-second timeout and served its
cached copy when the network lost. Six seconds is not "the server is broken", it
is "the operator is on a home connection".

Measured through the live site while the operator was stuck:

```
server answered /            0.012 s
Apache logged                200  55364 bytes delivered
Apache also logged           200  0 bytes      <- a zero-byte 200
page went on running         the previous release
```

**That `200 0` is the smoking gun**, and it is the worker's own abort: on losing
the race it calls `ctl.abort()` and answers from cache, which Apache records as
a 200 that delivered nothing.

**Why every escape failed.** A hard reload does not bypass a service worker.
Clearing site data does remove it — and then the next page load runs
`navigator.serviceWorker.register('/sw.js')` and puts it straight back. The
operator was told to clear and reload repeatedly; no sequence of those two
actions could ever have won, and that was knowable from the code before it was
asked of them.

**Fixed by removing the feature.** `sw.js` is now a kill switch — clears its
caches, unregisters itself, reloads open tabs — and the `register()` call is
gone from the page. Both halves are required: with the kill switch alone, every
load would install it, be unhooked by it, reload, and install it again.

An admin page for a live radio feed has nothing useful to show offline. Across
its whole life the offline shell delivered exactly one thing reliably: stale
code, twice tested against as if it were the current release.

### F-2026-08-14-39 — the copy was never a clipboard problem, it was a deadline
**Source:** operator, after a week of failed fixes · **Verdict:** our fault · **Closed: v3.2.27**

Five releases had treated this as a clipboard problem. Measured on real clicks
in a Chromium build, one click per row:

| | API called first | activation after | `execCommand` |
|---|---|---|---|
| execCommand alone | — | live | **true** |
| API resolved → exec | resolved | live | **true** |
| +2 s delay → exec | — | live | **true** |
| **+6 s delay → exec** | — | **expired** | **false** |
| **API REJECTED → exec** | rejected | **live** | **true** |
| API rejected + 6 s | rejected | **expired** | **false** |

The fifth row killed my own hypothesis, which was that the refused API call
consumed the activation. It does not. **Only elapsed time does**, and the window
is about five seconds.

Against an endpoint measured between **0.101 s warm and 7.85 s cold**. So every
copy was a race against a five-second clock, lost *silently* — `execCommand`
returns `false` and says nothing. The popup prefetch usually won it; the
prefetch is single-use, so a second copy from the same popup refetched and
usually lost. "Almost every time" was the operator clicking twice.

**Fixed by taking the clipboard off the critical path.** The bundle is fetched
first and opens in a box with the text already selected; the copy is the
operator's own second gesture, with the data in hand. Verified against a bundle
deliberately delayed to 8 s — the case that previously failed every time:
activation expired, box open, text loaded and fully selected.

**The lesson is about the shape of the bug, not the API.** A failure that
depends on how long the network took will look intermittent, will resist every
client-side fix, and will pass every test run against a warm cache.

### F-2026-08-14-38 — a megabyte to draw thirty-two rectangles
**Source:** the Apache access log, after three wrong client-side diagnoses · **Verdict:** our fault · **Closed: v3.2.28 and v3.2.29**

The log answered in one read what a day of browser theories had not:

```
/api/silence   1,128,636 bytes   repeatedly, seconds apart
/api/stations  1,305,698 bytes   repeatedly
/api/config        3,266 bytes   queued behind them
```

`/api/silence` carried **2,135 cells; the page drew 32**. It has always
discarded the rest on arrival — it draws on `threshold_met && bounds` and lists
on `alert`, and nothing else in the page reads a cell. **98.5 % of a megabyte,
thrown away on receipt, on a poll that repeats every few seconds.**

`/api/stations` was a quarter empty keys: `city` and `district` empty on 100 %
of rows, `self_beacon` false on 100 % (80 KB), `ai_org` empty on 97 %,
`symbol_overlay` on 62 %, `freq_mhz` absent on 65 %.

| | before | after |
|---|---|---|
| `/api/silence` | 1,128,636 | **30,435** (37×) |
| `/api/stations` | 1,305,109 | **939,134** |
| per poll cycle | 2.43 MB | **0.96 MB** |

**And this is where the other two findings come from.** Those megabytes shared
one HTTP/2 connection with everything else: the 3 KB settings request queued
behind them (F-40's empty settings panel), the shell request lost the service
worker's six-second race (F-40), and the evidence endpoint's cold path stretched
past the clipboard's five-second window (F-39). One cause, three symptoms, three
separate hunts.

**Method note, and it is the same one as F-15.** Three rounds of this were
diagnosed from the browser and all three were wrong; the access log settled it
immediately. It is now recorded twice. *When a browser symptom resists
explanation, read the server log first — not third.*

**Second method note, and the more uncomfortable one.** The operator supplied
the decisive constraint hours earlier — that load rarely spiked while the copy almost always failed — which rules out load as the variable and
points at something constant. I measured load, agreed the system was fine, and
carried on looking at load. A user's observation about their own usage is
evidence, and it deserves the same weight as a number I produced myself.

### F-2026-08-14-37 — a caveat cut in half, and nothing was checking
**Source:** reading an exported KM59 bundle · **Verdict:** our fault · **Closed: v3.2.26**

The v3.2.25 edit inserted two new caveats in front of a **continuation line** of
the `suspect_position` caveat instead of in front of a list element. Python
concatenates adjacent string literals, so it compiled, ran, deployed and shipped
in the Windows release without a murmur. Every exported bundle then carried:

```
"...this is the sender's error and not a decoding cell.silent counts
 CALLSIGNS, which are not witnesses. ..."
```

and, further down the array, the severed tail as a caveat in its own right:

```
"one, but if this number approaches 'silent' then the cell is not describing
 the region it is drawn on..."
```

So the one caveat explaining when a cell is **not** describing its own region
lost the clause that said so, and the fragment carrying that clause lost the
subject it referred to. The bundle is a document sent to strangers, and this
one had a paragraph cut in half.

**Two things worth keeping from it.**

*It was found by reading the output, not the code.* Three sessions had touched
this file that day. The defect surfaced the moment a bundle was actually read
end to end — which is the whole argument for the export-and-read method, now
demonstrated against our own work rather than a model's.

*Nothing could have caught it.* Adjacent string literals are valid Python, the
JSON was well-formed, the endpoint returned 200, and every test asked about
fields rather than prose. So v3.2.26 also adds the missing check: each caveat
must end in a full stop and must not begin in lower case unless it opens with a
known field name. That rule fails on the v3.2.25 output and passes on v3.2.26,
which is the only kind of test worth adding after the fact.

### F-2026-08-14-36 — the adaptive cache window has a floor, and the floor defeats it
**Source:** measured on the server while chasing the copy failure · **Verdict:** our fault

`silence_cells_cached()` holds its result for `max(2.0, build_s * 4)`. Its own
docstring says why the multiplier is there: *"a rebuild that takes longer than
its own TTL can never finish before the next caller starts another one."* The
floor puts that case straight back.

The window is set from the **last** build. A fast build grants a 2.0 s window;
the next build takes longer than that and has already outlived the window it
was given. Measured live, `/api/silence` once a second for 100 seconds:

| | |
|---|---|
| stations carrying a position | 145,135 |
| cells produced | 2,130 |
| answered from cache | 0.07–0.30 s |
| answered by a rebuild | 0.6–2.4 s |
| share that rebuilt | roughly one request in five |

So the walk over 145 k stations is, in practice, continuous.

**This answers the slowness NEXT.md was still carrying** — 1.7 s once, past 20 s
once. It was neither the `COUNT(DISTINCT ts)` nor the unindexed `cell` scans;
requests are queueing behind a rebuild that never stops for long. Third
hypothesis, and the first one that was measured on the server instead of
reasoned about in a harness. The `(cell, ts)` index shipped in v3.2.23 remains
free and remains beside the point.

**Second, smaller, and not biting yet.** An empty result is never cached: the
guard reads `if cells and now - built_at < …`, and `[]` is falsy, so every
caller during an empty stretch starts its own rebuild. Harmless today only
because the sole route to an empty result is the deaf guard below, which
returns in microseconds. It stops being harmless the moment an empty result
costs a full walk.

**Fix:** raise the floor — ten seconds is far more than the map needs — and
cache an empty result like any other.

**Measured after v3.2.24 shipped, and it is a partial result.** Same probe,
same server, 90 samples at 1 Hz against 2,125 cells:

| | before (v3.2.23) | after (v3.2.24) |
|---|---|---|
| median | ~0.15 s | **0.101 s** |
| p90 | — | **0.265 s** |
| over 0.5 s | ~1 in 5 | **7 in 90** |
| max | 2.4 s | **7.85 s** |

The frequency of the walk fell by roughly the factor the floor predicts, and
the common case is now firmly sub-quarter-second. **The tail did not go away**,
and one sample at 7.85 s is worse than anything seen before the change.

It was the *first* sample of two consecutive probes, which looked like a
cold-cache cost — and then it refused to reproduce: a deliberate 150 s idle
followed by a cold request measured 2.0 s, and the rebuild after it 0.086 s.
The server has other pollers (both map views) keeping the cache warm, so the
state at the moment of any given request is not controllable from outside.

**Recorded as open, not chased.** What is established is that the walk now runs
about a fifth as often; what is not established is what makes an occasional
rebuild cost eight seconds instead of one. That is a fourth hypothesis waiting
to be formed, and this endpoint has already retired three.

### F-2026-08-14-35 — the deaf guard is right, and invisible
**Source:** operator, "copy still doesn't work" · **Verdict:** our fault

`silence_cells()` opens by refusing to judge (`station_db.py:1370`):

```python
if self.last_ingest_ts and (now - self.last_ingest_ts) > 600:
    return []
```

That refusal is correct and should stay. If we have heard nothing for ten
minutes, everyone looks silent and none of it is true.

But `[]` is the same value as *nothing is silent anywhere in the world*, and
three consumers read it that way. At 09:17:12 on 2026-08-14, within one second:

| consumer | what it did |
|---|---|
| `/api/silence` → map | dropped all 2,130 cells |
| monitor loop | logged **28** `[silence] cleared` and **2** `[prop] cleared` |
| monitor loop | logged **5** `[silence] back on the air` — `STN023-7`, `STN024-R`, `STN025-7`, `ARSTRA`, `HELIO` |
| `/api/silence/evidence?cell=NM58` | **404** `"no current silence data for NM58"` |

Nothing had ended. Nobody came back on the air. The feed came back.

**That 404 is the copy failure the operator reported.** Measured inside the
window: `/api/silence` answered `{"cells": []}` in 0.005 s; sixty seconds later,
2,130 cells in 7.09 s. The button did exactly what it was written to do — it
showed the server's message — and the server's message blamed the cell.

Worth being exact about what is wrong. The guard is not too aggressive, the
threshold is not too low, and the button is not broken. **The defect is that a
refusal to answer is encoded as an answer.** Three layers then reported that
answer to the operator as fact, and two of them phrased it as good news.

**Fix:** deaf is a state, not an empty list. While deaf, nothing is cleared,
nothing comes back on the air, the map says why it has no cells, and the
evidence endpoint says we cannot see rather than that the cell does not exist.

**Three mass clears remain unexplained.** Over the same 13 hours there were four
moments where five or more cells cleared in the same second, and only one had a
feed gap behind it:

| when | cells cleared | feed gap in the preceding 30 min |
|---|---|---|
| 2026-08-13 23:49:55 | 25 | none |
| 2026-08-14 08:04:22 | 14 | none |
| 2026-08-14 08:21:17 | 18 | none |
| 2026-08-14 09:17:12 | 28 | 729 s, ending 5 s earlier |

The service restarted at least three times across that window (PIDs 560568 →
599811 → 601269 → 603601) and the first three cluster near those restarts — but
a restart cannot produce this, because `_silence_active` lives in memory and a
fresh process has nothing to clear. A candidate without an explanation, left
alone on purpose: two earlier hypotheses about this endpoint cost a release
each.

### F-2026-08-14-34 — the feed can stop for twelve minutes without a single log line
**Source:** looking for what made the feed deaf · **Verdict:** our fault

`aprs_connection.py:172` reads the APRS-IS stream with `await reader.readline()`
and no timeout. A TCP connection that half-dies — the peer stops sending but
never sends FIN — parks there indefinitely. There is no read watchdog, and
nothing logs the wait.

Measured across 13 hours of journal and 3,773,541 logged packets, exactly three
gaps over 90 s:

| gap | when |
|---|---|
| 94 s | 2026-08-13 21:31:52 |
| **729 s** | **2026-08-14 09:05:08 → 09:17:17** |
| 95 s | 2026-08-14 09:24:05 |

Everything the process said during those twelve minutes:

```
09:05:18  [telegram] poll error: TimeoutError: The read operation timed out
09:12:12  [station-ai] DeepSeek peak-pricing window — deferring batch
09:14:58  [telegram] poll error: TimeoutError: The read operation timed out
```

Not one line about APRS-IS. The feed is the one input the whole product depends
on, and it is the only one with no liveness check on it.

Only the 729 s gap crossed the 600 s deaf threshold, which is why this became
visible at all. The two 95 s gaps passed unnoticed and unlogged, and would have
gone on doing so.

**Fix:** a read deadline on `readline()`, a log line when it fires, and a
reconnect after it.

> **Decided 2026-08-14, deferred to the next working window.** F-34, F-35 and
> F-36 are accepted as written and ship together — separately they are half a
> fix, and F-35 alone would make a silent stall merely quieter. F-33's second
> error gets a **`suspect_position` count carried on the cell** rather than a
> deletion: a station on the wrong continent should be visible as a doubt, not
> removed from a count the operator is reading. F-25 — counting sites and gates
> instead of callsigns — stays under consideration.

### F-2026-08-14-33 — NM58: a cell that exists only because of two counting errors
**Source:** operator, noting a cell near Mongolia that held American callsigns · **Verdict:** ours to count, not ours to parse

A grey chronic cell in western China, 4 of 4 silent, holding `STN026-B`,
`STN026-D`, `STN026-N`, `STN027-N`. Verified against live data:

```
STN026-B  38.76N  90.799E   gateway   gated by STN026-BS
STN026-D  38.80N  90.799E   gateway   gated by STN026-DS
STN026-N  38.80N  90.799E   gateway   gated by STN026-NS
STN027-N   38.48N  90.42E    gateway   gated by STN027-NS
```

**Two independent errors stack to produce this cell.**

*One — four entries, two owners.* Three of them are SSIDs of a single base
callsign, each gated by its own `-S` server: D-Star gateway modules, not four
radios. Collapsed to owners the cell is **2 of 4**, below `min_silent = 3`, and
would never appear at all. This is F-25 with a concrete live case, and it is
ours to fix.

*Two — the longitude sign.* STN026 is an Illinois callsign and STN027 is US
east-coast; 38.6 N / 90.2 **W** is St. Louis. These gateways beacon **+90.8**
where they mean **−90.8**, a missing minus in the gateway's configuration,
which lands them in western China.

**That second one is NOT our bug**, and it was worth checking rather than
assuming. Both position paths were read: the uncompressed regex captures
`([EW])` and `_ddmm_to_decimal` negates on `S`/`W`; the compressed decoder uses
`lon = -180 + b91/190463`, where the sign is intrinsic to the formula. And the
decisive argument is not the code but the map: a parser that dropped the
hemisphere would mirror **every** western-hemisphere station, and the worldwide
distribution is plainly normal.

**This is also F-23 with its mechanism named.** "A gate whose links are mostly
anomalous is probably misplaced" now has a cause behind it: an operator omits
the minus, and every distance measured through that gate is wrong by half a
planet. Worth carrying into the F-22/F-23 package — a gate on the wrong
continent will manufacture openings from everything it hears.

**Verified against the wire, 2026-08-14.** The entry above reasoned the missing
minus out of the code and said so. It is now confirmed from the packets, with a
control. `comment` stores the info field verbatim (`packet_parser.py:744`), so
the raw beacon reads straight out of the registry:

| record | info field | result |
|---|---|---|
| `STN026-B` hotspot | `!3845.58ND09047.94E&RNG0001/A=000010` | 90.799 **E** → NM58, western China |
| `STN026-1` tracker | `/190018z3845.57N/09047.93W-PHG2051` | 90.799 **W** → EM48os, Missouri |

One operator, one site, the same coordinate to two decimal minutes, opposite
hemispheres. The parser is decoding exactly what was sent. **Not our bug —
confirmed now, rather than argued.**

**Scale.** US callsign, eastern longitude, *and* an MMDVM / D-Star / Pi-Star
signature in the beacon text: **178 stations across 92 grid squares**. Relaxing
the filter to callsign and hemisphere alone gives 610, but that sweep pulls in
objects and non-amateur identifiers, so 178 is the number to quote.

**Two details the original entry did not have.**

- The cell holds a *fourth* record, `STN026 B` with a space — the same hotspot
  re-beaconed as an APRS Object by `STN026-GS`. It is already excluded by
  `is_object`, which is that exclusion doing its job.
- Every one of them is **self-gated**: `STN026-B` arrives via `STN026-BS`, `-D`
  via `-DS`, `-N` via `-NS`, `STN027-N` via `STN027-NS`. The gate is the station's
  own APRS-IS uplink, so `shared_gate` can never fire here — four beacons
  sharing one power supply present as four distinct gates. That is the sharpest
  form of F-25 so far: **a gate count does not measure independence when a
  station is its own gate.**

### F-2026-08-14-32 — `esc()` is a text-node escaper, and four sinks used it for attributes
**Source:** found while reading, chasing an unrelated question · **Verdict:** our fault · **Security**

`esc()` builds a text node and reads back `innerHTML`, so it escapes `& < >`
and **deliberately leaves quotes alone** — exactly right between tags, and
wrong inside an attribute, where one `"` closes the value and everything after
it is parsed as markup. Nothing in the name says which context it is for, so
call sites used it for both.

| sink | data | reachable by |
|---|---|---|
| `title="…"` on a message row | message text, packet-derived, unbounded | admin |
| `href="…"` on a station URL | URL from a beacon comment | admin + public |
| `title="…"` on a location cell | city/district | admin |
| inline `onclick` **and** the text, map popup | **Object name — no escaping at all** | admin + **public** |

**The last one is the sharp one.** `_RE_OBJECT` is `^;([^\*]{9})\*`: an APRS
Object name is nine characters of anything except `*`, and it **overwrites
`callsign`**. That value went into a JavaScript string built by concatenation —
the only place in the file that made code out of packet data. Nine characters
caps what fits, but the boundary was genuinely crossable, and it is reachable
from the public view by anyone who can put an object on APRS-IS.

That it was an oversight rather than a judgement is visible two hundred lines
away, where the same value is defended with
`String(r.callsign).replace(/'/g,'')`. The v3.2.3 audit closed the text-node
cases; the attribute cases survived because the helper looked like it covered
them.

**Fixed in v3.2.23.** A separate `escA()` for attributes, used at the three
`title`/`href` sites; and the popup no longer generates code at all — the
callsign travels in a `data-cs` attribute read by a delegated click, which also
survives Leaflet rebuilding the popup from a string.

**Verified against a real payload**, not a source read. With an object name of
`a"'<b>cde`: the value round-trips intact through the data attribute, renders
as text, produces no extra elements, leaves no `onclick` in the markup, runs no
script, and the detail click still receives the exact original string. The URL
and message-title sinks were each driven through their real functions with
`https://x" onmouseover="…` and the matching message text — attribute intact,
no handler injected, nothing executed. One further `title="'+ti+'"` was checked
and cleared: `ti` comes only from the i18n dictionary.

**The lesson is the name.** A helper that is correct for one context and
dangerous in another, with a name that mentions neither, will be misused — and
the misuse reads as careful code. `esc` / `escA` at least forces the choice to
be visible at the call site.

**Shipped alongside, and honestly a disappointment: the `(cell, ts)` index.**
`cell_silence_history()` runs four `WHERE cell = ?` queries per evidence
request and the primary key is `(ts, cell)`, so none of them could use it.
Adding the index was meant to explain an endpoint measured at 1.7 s live and
once over 20 s. Measured on 80 000 synthetic rows: **110.7 ms → 89.7 ms, 1.2×**,
with the plan confirming a covering index. Real, free, kept — and nowhere near
enough to account for what was seen live.

So **two hypotheses about that slowness have now been wrong**: first that my own
`COUNT(DISTINCT ts)` caused it (it can use the primary key, so no), then that
the unindexed per-cell scans did (1.2×). The cause is still unmeasured. The
remaining candidates are the registry walk behind `silence_cells_cached`
(0.3–0.9 s at 165k stations) and what happens on a cache miss when several
callers arrive at once — which is where the next measurement should start,
on the server rather than in a synthetic harness.

### F-2026-08-14-31 — chronic moves from "how often" to "the same faces"
**Source:** measurement requested by the operator · **Verdict:** improvement

Persistence never fired: measured across 38 live alerting cells the busiest
reached 0.63, nowhere near the 0.90 cut. Measuring the other axis — of the
times a cell alerted, how often was each station one of the missing — showed
why the question was wrong:

| cell | alerts in | same cast |
|---|---|---|
| FG46 | 7 % of runs | **0.99** |
| DM90 | 2 % of runs | **0.82** |
| DM34 | 5 % of runs | **0.87** |

A cell can alert almost never and still produce the identical set of silent
stations every single time. "How often does this cell alert" was never the
question; **"is this the same thing again"** is.

**Live distribution across the 38:** mean recurrence 0.80–1.00 in 14 cells,
0.60–0.79 in 16, 0.40–0.59 in 5, 0.20–0.39 in 3, none below 0.20. Seventeen
cells contained no unusual station at all; twenty-one contained at least one
below 0.35.

**Not degenerate, which was the worry.** Only 4 of the 38 had their whole cell
silent, so recurrence is not high by arithmetic. Partial cells still averaged
0.69.

**The minimum decides, not the mean** — and this is the part worth keeping.
GG57 averages 0.66, which reads as thoroughly habitual, and contains a station
at **0.06**: one that is almost never among the missing, silent now. The
average hides precisely the case that matters. So a cell is chronic when
**every** station currently silent is one it usually misses; one surprise is
enough to make it news.

**Shipped in v3.2.21**, threshold 0.35 (the operator's choice, from 0.35 vs
0.20 — 21 alerts survive rather than 12, and starting permissive is the safer
direction after being burned once by tuning on thin data):

- `recurrence` per silent station and `novel_stations` in the cell and the
  bundle, so the verdict can be checked rather than taken
- the popup names them: *"New here: STN028-3 — normally not among this cell's
  missing stations"*, which is the sentence an operator can act on
- the AI prompt gets the same, named, instead of inferring from how often the
  cell alerts
- `persistence` is still published — it is real, it just decides nothing now

**Cost:** history is read only for cells that met the threshold, a few dozen
rather than a few thousand, cached for a minute beside the persistence figures.

**And a smaller trap avoided on the way.** The first version published
`recurrence` for every cell, including the ones never queried — where it came
back as zeros, which reads as *"none of these stations is ever normally
missing"*, the strongest claim the field can make. Now it is omitted unless
the cell was actually measured. That is the fourth time in two days an
unqueried or tautological number nearly went out as a measurement; the pattern
is worth naming on its own: **a field that is absent is honest, a field that
is zero because nothing was asked is not.**
**Source:** operator, OM79 popup · **Verdict:** our fault

Reported: a popup reading **"Regional silence (possible outage)"** in red, with
the AI note underneath saying

> `[event_expired/high]` The cell has been alerting in **every snapshot**, and
> the silent stations are chronically absent, indicating this is normal state
> rather than a new outage.

The page contradicted itself — alarming colour, dismissive prose — and the
operator asked the right question: why do only cells with an AI note say
anything about being chronic, and why are they all still red?

**The AI was wrong, not the colour.** OM79 has alerted in **731 of 1761 runs —
42 %**. It is not chronic under any threshold.

It said so because `_cell_context_stats()` was fed `snapshots` and
`alerting_snapshots` from `cell_silence_history()`, and both counted the cell's
own stored rows. Only alerting cells are ever stored, so `alerting == snapshots`
was **true for every cell, always**, and the prompt asserted as fact:

> "this cell has been alerting in every stored snapshot — the current state is
> its normal, not a change"

Every cell's prompt carried that line. The model repeated it and stamped it
`/high`.

This is the third place the same construction artefact appeared — the evidence
bundle (F-26), the popup's persistence figure (fixed in v3.2.16), and now the
AI prompt. **This one was the worst of the three**, because it did not present
a number for a reader to weigh: it presented a conclusion, in prose, with a
confidence tag, to an operator who cannot see the query behind it.

**Fixed in v3.2.20.** `cell_silence_history()` now reports `snapshots` as the
number of snapshot **runs** since the cell was first seen, matching what the
cell list already does, and the prompt states the real ratio and draws the
right conclusion from it:

```
this cell has alerted in 400 of the 1000 snapshot runs taken since it was
first seen (40%). So it alerts intermittently, and has recovered in between
— do not describe it as permanently or chronically silent.
```

A genuinely permanent cell still reads as chronic; verified both directions.
Live notes are not persisted across a restart, so the deploy clears the stale
ones by itself.

**The lesson is about blast radius, not about the bug.** One wrong denominator
reached three surfaces, and the order in which they were found was the reverse
of the order in which they mattered: the JSON field first, the popup second,
and the sentence a person actually reads last. When a number turns out to be
meaningless, the question is not "where is it computed" but **"who repeats
it"** — and a model that has been handed a false premise will state it more
confidently than the field ever did.

### F-2026-08-14-29 — eight hours of data: `chronic` cannot fire, and the gate rule is right
**Source:** operator, asking for the alert definitions to be re-evaluated on the accumulated data · **Verdict:** measurement, two answers

**One: the chronic mechanism is inert.**

| | |
|---|---|
| cells meeting the threshold | 38 |
| cells reported as `alert` | **38** |
| cells reported as `chronic` | **0** |
| alerts caused by passing a cell's own peak | 0 |

Persistence across the 38: 23 below 0.25, 11 at 0.25–0.49, 3 at 0.50–0.74, and
one at 1.00 with only 21 snapshots — too young to qualify. The highest value on
a cell with real history is **0.725**, and among the long-lived cells
**0.625** (RE43: 1114 alerting of 1781 runs, ~12 days).

So nothing approaches the 0.90 cut, and `alert` is currently identical to
`threshold_met`. The redefinition shipped in v3.2.15 is, on this data, a no-op.
That is worth stating plainly rather than leaving as a quiet success.

Two readings are now consistent 8 hours apart: cells do not alert permanently,
they alert **intermittently**, topping out around 60–70 % of runs.

**Two, and this closes a question NEXT.md left open: the single-gate rule is
not too strict — shared gates are genuinely rare.**

Distinct gates behind each alerting cell's silent stations:

| distinct gates | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| cells | 1 | 5 | 13 | 11 | 3 | 2 | 2 |

Exactly **one** cell has all its silent stations behind a single gate, and it
is already labelled `shared_gate`. Relaxing the rule to "one gate carries the
overwhelming majority" would reclassify exactly one more (DM35, 80 %). Most
alerting cells have their silent stations spread over three or four gates,
which is not one path failing. **`outage` is doing honest work.**

NEXT.md had framed a near-zero `shared_gate` rate as evidence the rule was too
strict to matter. It is the opposite: the rate is low because the situation is
rare, and the branch fires exactly when it should.

**What to do about the 0.90 cut — the operator's call, with numbers now
attached.** Lowering it to 0.5 would demote three cells of 38 (RE43 0.625,
DM52 0.567, IM63 0.725). That may well be right: a cell alerting in 63 % of
1781 runs over twelve days is not reporting news. But two observations of one
night and one morning is still a thin basis, and the alternative — accepting
that `chronic` is dormant infrastructure that fires only on genuinely permanent
cells — costs nothing and misinforms no one.

**A better axis, recorded not built.** What the outside readings actually
objected to was never "this cell alerts often" — it was **the same callsigns,
every time**. A cell alerting 63 % of the time with the same three stations is
describing those three stations' habits, not a region. `silent_calls` is
already stored per snapshot, so "how many of the currently-silent callsigns
were also silent in most previous alerts of this cell" is computable today.
That is probably the measurement F-26 was reaching for, and persistence is a
proxy that happens not to discriminate. Belongs to F-04.

### F-2026-08-14-28 — the reload guard recorded intent, not outcome
**Source:** operator, reporting a Chrome tab stuck on the VPS's 3.2.17 · **Verdict:** our fault · **Confidence: plausible, not confirmed**

The version watch reloads a tab when the server reports a build newer than the
one the tab is running, with a guard against looping:

```js
if(sessionStorage.getItem('aprs.reloadedFor')===v)return;
sessionStorage.setItem('aprs.reloadedFor',v);   // written BEFORE the reload
location.reload();
```

The guard is keyed on the version it was *trying* to reach, and written before
knowing whether the reload arrived anywhere. So one failed attempt disables the
mechanism for the rest of the session.

**And there is a way for the attempt to fail that we built ourselves.** The
service worker answers a navigation from cache when the network loses a 6 s
race — which is exactly what a service restart looks like. A reload issued
during a deploy therefore comes back on the **old** build, with the guard
already set. The tab is then stranded on the old build until it is closed:
`sessionStorage` survives an ordinary reload, so reloading again cannot help,
which is precisely what "can't come back to itself" describes.

Three deploys inside fifteen minutes (v3.2.15, v3.2.16, v3.2.17) made that
window easy to land in, and the check also fires on `visibilitychange`, so
returning to the tab during a deploy is enough.

**Fixed in v3.2.18:**
- Bounded retries keyed on outcome: up to three attempts per version, spaced 90
  s apart. Enough to survive a restart, never enough to spin.
- The cached shell is deleted immediately before reloading, so the fallback has
  no old build left to answer with. `/api/info` answered moments earlier, so the
  network is known up; the cost if it drops inside that window is a slower load
  rather than a silently stale one, and the retries cover it.

**Verified** on the real function with only the reload counted: the first
attempt reloads and records `n:1`, an immediate second call is refused, a call
after the 90 s spacing reloads and records `n:2`, `n:3` stops entirely, and a
matching version touches nothing.

**The diagnosis was then checked, and it did not hold.** Three things came back
against it:

- `sessionStorage.getItem('aprs.reloadFor')` → `null`. I had also given the
  wrong key first: the old code wrote `aprs.reloadedFor`, so that was the one
  worth reading. It was `null` too.
- `window.BUILD` is injected correctly — the served page carries
  `window.BUILD="3.2.18"`, so the "the watch never ran" theory fails as well.
- The operator's own screenshot settles it: the legend in it contains
  "Long-standing, not a new event", an entry that only exists from v3.2.17. The
  tab **had** updated, and the page was live and counting.

So whatever "could not come back to itself" described, it was transient and had
resolved by the time the screen was captured — plausibly the two-to-three
minute HTTP/2 drain of F-19, or simply three service restarts inside fifteen
minutes. It is now unfalsifiable: `sessionStorage` is per tab and survives a
reload but not a close, and my own first advice was to hard-reload or reopen
the tab, which destroyed the only evidence that could have settled it.

**Two lessons, and the second is the expensive one.**

*Ask for the evidence before prescribing the cure.* The diagnostic line and the
fix went out in the same breath; the fix's side effect was to erase the data
that would have tested it.

*Three theories, none confirmed.* Stranded guard, missing `window.BUILD`, and
before those a service-worker theory the operator disproved. This is the same
pattern already recorded on F-19 — client-side reconstruction, confidently
argued, wrong — and it repeated here despite being written down. What actually
resolved F-19 was a server-side log; what actually resolved this was a
screenshot the operator had already sent.

**The fix ships anyway and is kept**, on its own merits: a guard that
suppresses retries based on intent rather than outcome is wrong regardless of
what stranded this particular tab. But it is a hardening, not a repair of a
confirmed fault, and the log should say so.

### F-2026-08-14-27 — the operator read the map better than the map read itself
**Source:** operator, live map · **Verdict:** our fault (three of them)

Two observations, and a question that turned out to be the sharpest of the
three: *"iGate failure and One shared gate are the same colour. And the grey
areas have no legend entry — you do realise that?"*

**1 — The legend listed two entries with identical swatches.** `igate` and
`shared_gate` were both `#f5c211`. That undoes exactly the distinction v3.2.12
existed to make: `igate` means the gate was *seen* to go quiet, `shared_gate`
means one gate carries every silent station and we cannot see it at all —
different evidence, different confidence. Worse than not distinguishing them:
the legend printed two separate lines with the same colour beside each, which
tells a reader the difference is real and then refuses to show it.
`shared_gate` is now orange `#ff7800`, on the map and in the alert list.

**2 — I shipped grey without a legend entry.** Chronic cells were drawn in
`#77767b` in v3.2.15 and nothing on the page said what grey meant. I was not
aware; the operator was. Added.

**3 — And looking for the legend found a regression I had shipped.** v3.2.15
changed the map to draw on `threshold_met` instead of `alert`, so chronic
cells would stay visible. But `load_silence_history()` reconstructs past
snapshots from the stored rows and emits only `alert` — no `threshold_met`. So
since v3.2.15 **every historical cell failed the filter and the timeline
replayed empty.** Fixed by emitting `threshold_met` from the stored column,
which is the raw threshold result and therefore exactly the right value;
`chronic` is reported false for a replayed instant rather than invented.

**The lesson is about where the check belongs.** Changing the field a renderer
filters on is not a local edit — it is a change to a contract, and the other
producer of those dicts is in a different file and a different language's worth
of distance away. The live view looked correct, which is why nobody caught it:
the regression was only in the replay, and the replay is the half nobody
watches while deploying.

Fixed in v3.2.17.

**And the fix had a tail, reported from the operator's own screen (v3.2.19).**
The legend sat at `bottom:50px` while the timeline occupied `bottom:8px` plus
about 54 px of its own height — the same band. The timeline is painted later,
so it covered the legend and cut the text in half. Adding a seventh entry did
not create the collision, it made it impossible to miss.

Both are now stacked in one bottom-anchored flex column, so neither can cover
the other and the legend drops to the map's edge when the timeline is hidden.
The legend also wraps instead of overflowing: seven entries no longer fit one
row on a laptop, and an eighth would not fit anywhere.

Measured at 1140 / 980 / 820 / 640 px: no overlap at any width, no overflow at
any width, the legend growing to two rows as it narrows, the timeline still
full width and still clickable, and the legend still transparent to clicks.

**Worth naming:** two absolutely-positioned overlays anchored to the same edge
have no relationship until one of them changes size, and then the one painted
later silently wins. A stacking context is the fix; measuring only the element
being changed is what misses it.

**Still open, and a deliberate trade-off rather than a bug:** the legend is
`display:none` below the mobile breakpoint. On a phone the map now has red,
orange, yellow and grey cells with nothing on screen saying what any of them
mean. That predates this work but the added colours make it matter more.

### F-2026-08-13-26 — a cell that has alerted in every snapshot it has is not alerting
**Source:** three silence readings, cells DN57 / EN03 / one more · **Verdict:** our fault

Three separate cells, three separate readings, one verdict — and the numbers
are what make it final:

```
DN57   198 / 198 snapshots alerting     3 silent / 6 baseline
EN03   860 / 860 snapshots alerting     4 silent / 5 baseline   (peak 9/9)
—      314 / 314 snapshots alerting     4 silent / 8 baseline
```

Every stored snapshot of all three has been in alert. The readings put
94–99 % on "artefact of station selection, not a new event", and the phrasing
of one of them is the finding itself: *the alert is essentially describing the
cell's long-standing monitoring state.*

**This is the evidence F-17 was waiting for, and it settles the measurement
half of it.** A cell alerting in 100 % of its history is not reporting an
event; the word `alert` is being spent on a permanent property of the cell.
The product decision — suppress, mark `chronic: true`, or redefine `alert` —
is still the user's, but it is no longer a decision without data. The ratio
that decides it is already stored: alerting snapshots over total snapshots, per
cell, and `cell_silence_history()` already returns it.

**Decided by the user: redefine `alert`.** I had recommended marking `chronic`
and leaving `alert` alone, and warned that redefining it would retroactively
change what the 860 stored snapshots mean. The user chose redefinition anyway,
and the objection turned out to be answerable rather than fatal — it was an
argument against redefining the *stored* value, not against redefining the
*reported* one.

**Closed: v3.2.15.** The split is the whole design:

- **`silence_history` still stores the raw threshold result.** The column keeps
  its original meaning, the 860 snapshots still say what they always said, and
  persistence stays recomputable. `record_silence_history()` calls
  `silence_cells()` with no history path precisely so it gets the raw value.
- **`alert`, as reported, is narrower**: the threshold is met AND either the
  cell is not chronic or it has gone past its own worst. Chronic is defined as
  alerting in ≥ 90 % of at least 12 snapshots spanning at least 24 h.
- **`threshold_met` carries the old meaning** so nothing is hidden, alongside
  `chronic`, `persistence`, `snapshots`, `alerting_snapshots` and `peak_silent`.

**Past its own worst still alerts.** That is the case plain suppression would
have hidden, and it is why option 1 was the wrong shape: a chronic cell going
from 4 silent to 10 is exactly when someone should be told.

**The map draws on `threshold_met`, not on `alert`.** Removing chronic cells
from the map would have been hiding the measurement rather than judging it, so
they stay — grey and fainter, with the popup saying "alerting in 860 of its 860
recorded snapshots". The alert panel, the notifications and the AI notes use
the narrow `alert`, which is where the noise and the cost actually were.

**Verified** against a synthetic history: a cell alerting in 900 of 900
snapshots is demoted while keeping its cause and shared-gate attribution; a
cell with five snapshots still alerts; the same chronic cell alerts again at 10
silent against a stored peak of 9; and with no history path the output is
byte-for-byte the old shape, which is what protects the stored column.

Persistence is read with one grouped query cached for a minute — it moves over
hundreds of snapshots, so rebuilding it per cell scan would be work for a
number that cannot have changed. If the history cannot be read, nothing is
chronic: an alert must never be narrowed away by a failure to read the very
evidence that would justify narrowing it.

**Corrected in v3.2.16, and the live deploy is what caught it.** The first run
on the VPS returned `persistence: 1.00` for all 39 threshold-met cells —
every single one, to two decimal places. A real measurement does not do that.

`record_silence_history()` stores **only cells that met the threshold** (line
1146; worldwide, storing every cell with one silent station produced 1000+ rows
per snapshot). So a cell's stored rows are all alerting rows, and
`SUM(alert)/COUNT(*)` is 1.0 for every cell **by construction**. It was not
measuring persistence at all, and the popup was telling the operator
"alerting in 857 of its 857 recorded snapshots" as though that meant something.

The honest denominator is how many snapshot **runs** happened since the cell
first appeared. Runs are shared — one pass writes the same `ts` for every cell
— so the distinct timestamps are the run log, and a cell's position in it is
one `bisect`. On the synthetic history the difference is the whole finding:

| cell | old | corrected | verdict |
|---|---|---|---|
| EN03, alerting in ~every run | 1.00 | **0.996** of 904 runs | chronic, correctly demoted |
| a cell alerting 20 times in a fortnight | 1.00 | **0.047** of 424 runs | **not** chronic — and the buggy version would have silenced it |

That second row is the damage the bug would have done: an intermittent cell —
the one thing a monitoring page must never suppress — read as fully persistent
and demoted. The regression test now covers it explicitly.

**Worth keeping as a rule.** Both the synthetic tests and the code review
passed this. What exposed it was a number from production that was too clean:
39 cells agreeing to two decimals is not a result, it is a tell. A ratio whose
numerator and denominator come from the same filtered set will always be 1.0,
and no amount of testing the arithmetic will show it — only asking what the
denominator actually counted.

**And then the corrected number dissolved F-26's own premise.** Measured
properly on the live VPS:

| persistence | cells (of 41 meeting the threshold) |
|---|---|
| below 0.40 | 29 |
| 0.40 – 0.74 | 10 |
| 0.95 – 1.00 | 2 — and both are younger than 24 h |

EN03, the cell three outside models called a chronic artefact on the strength
of "860 of 860 snapshots alerting", has alerted in **857 of 1787 runs — 48 %**.
It is intermittent, not permanent. Nothing currently qualifies as chronic, so
`alert` is back to 41 and the redefinition changes nothing in practice today.

**The readings were misled by our own export, and so was I.** "Alerting in
every stored snapshot" was true of every cell in the file and therefore said
nothing about any of them; all three models built their central claim on it,
at 94–99 % confidence, and I built a release on it. That is the export
actively misinforming a reader, which this project's own ordering puts above
everything else — and it reached the outside world before it reached us.

**Not retuning today.** The 0.9 threshold now has a real distribution behind
it and could plausibly move to 0.5, which would demote two or three cells. But
adjusting a rule on the same day its measurement was first believed is the
mistake already recorded against the quake radius, and one snapshot of one
evening is not a calibration. The numbers are the input to F-04; that is where
this belongs.

**What stands regardless:** the split between what is stored and what is
reported, `threshold_met` beside `alert`, the map drawing on the measurement
rather than the judgement, and a persistence figure that now means what its
name says. The mechanism is right even though its first premise was not.

### F-2026-08-13-25 — a shared gate that is alive still means the stations are not independent
**Source:** same three readings · **Verdict:** our fault
**Closed: v3.2.25**, as a qualifier rather than a denominator — the operator's
call, and the cheaper half of the right answer.

Cells now carry `sites` (distinct operators), `sites_colocated` (additionally
merged within 200 m), `independent_gates` and `self_gated`. A cell with fewer
than `min_silent` operators is demoted from `alert` to `threshold_met`: still
measured, still drawn, greyed like a chronic cell, with the reason in the
popup. No "past its own peak" escape hatch, unlike chronic — a cell that has
never held more than one operator does not become a regional outage by having
a worse day.

**Not the denominator, and the reason is cost.** Counting the *ratio* by site
would mean collapsing the baseline too, which means grouping every station in
the cell rather than the three-to-nine silent ones. The walk is already the
performance problem (F-36); the silent set is free, the baseline is not.

**The proximity count is reported and never applied.** A position cannot tell
a club site with two callsigns from two neighbours with separate power, and
collapsing the second case deletes a real independent witness. So it is
published for a reader and decides nothing.

**Predicted before deploying, then measured after.** The prediction was: eight
cells demote, `OL16` and `OM62` among them, and `PN36` **keeps** its alert
because it has three operators and only the unapplied proximity rule would
have caught it.

| | |
|---|---|
| demoted by `few_sites` | **8** — FG46, HH19, NM58, OI88, OL16, OM51, OM56, OM62 |
| any demoted cell still alerting | **none** |
| `PN36` | sites 3, colocated 2, **still alerting** — exactly the withheld case |
| cells with **no** independent gate at all | 3 — RE43, NM58, HH19 |
| cells proximity would collapse further | 6, one of them alerting |

Alerting went 11 → 10, not the 9 predicted, because the world moved between
the two samples: `OL16` and `OM62` dropped out as expected and a new cell,
`OM67` (14 silent stations, 14 operators), arrived. The rule did exactly what
was predicted on every cell present in both samples.

**NM58, the case that started this:** `sites` 1, `independent_gates` 0,
`self_gated` 3, `suspect_position` 3. Four separate reasons on record not to
call it a regional outage, where a fortnight ago it was one.

**What the next measurement is for.** Six cells would collapse further under
the proximity rule and one of them is alerting. That list, after a few days,
is the evidence for whether 200 m is the right radius and whether the rule
should ever be applied rather than printed.

In EN03 all four silent stations use gate `STN029-WX`, and two pairs are
effectively co-located — 43.78/-99.90 with 43.77/-99.88, and 43.69/-99.89 with
43.68/-99.89. The gate is **healthy**, last heard 720 s ago.

Because the gate is alive, `gate_active()` returns True and the cause falls
through to **`outage`** — our most alarming label — for what is plainly four
dependent observations behind one path. F-01's `shared_gate` cause only fires
when the shared gate is silent or untracked. The case where the gate is fine
and the dependency is still total has no label at all.

Two distinct things are being counted as independent and neither is:
- **co-located pairs** a hundred metres apart, which cannot fail separately;
- **one shared gate**, alive or not.

Checked while writing this: `is_object` **is** already excluded from silence
detection (station_db.py:1187), so these are not APRS Objects. What they are
instead is worth one query before any code — four co-located `…SVR`/`…SVS`
pairs arriving through a single gateway look like one upstream feed rather than
four radios, and if so the ratio's denominator is wrong at the source.

**Earns:** the bundle should carry, per cell, how many distinct sites and how
many distinct gates the silent set actually represents. Four stations at two
sites behind one gate is a different sentence from four stations going quiet.

### Provenance note for F-22 … F-24 — the readings were selected, not sampled
The four propagation readings behind F-22, F-23 and F-24 were **chosen by the
user**: every link they could find originating around GLENT, British Columbia,
put side by side so the correlation between them would be visible. There are
no others from that set.

This must be read two ways.

**It weakens nothing in the counts.** `samples: 6` and the anomaly figures come
from the gate's own counters; which links a human chose to export does not
change them. F-23 and F-24 stand.

**It is the stronger half.** Selecting by receiving area is exactly what F-22
proposes the code should do — group by the receiving gate instead of by the
midpoint's Maidenhead field. The user performed that grouping by hand, and it
immediately surfaced what four separate popups could not: one gate, several
unrelated distant senders, `opening: null` on every one. F-22 is therefore not
an untested proposal. It is a method that has been run once, manually, and
worked.

What must NOT be done with this set is treat the four readings as four
independent confirmations. They are one correlated observation of one area,
which is precisely why it was informative.

### F-2026-08-13-24 — `mean_km` and `sigma_km` are not a mean and a σ, and every reader has computed with them
**Source:** four propagation readings (STN030-5 ×2, STN031-8, STN007-9) · **Verdict:** our fault

`STN031-8` reported `samples: 6, mean 1466.2, sigma 0.0` on a 1466.2 km link.
The reading concluded, reasonably, that all six samples must be at the identical
distance. They need not be. From station_db.py:755:

```python
st = self._gate_stats[gate] = [0.0, dist, 0.0]   # first packet seeds mean, var = 0
st[1] = (1 - a) * mean + a * dist                # a = 0.05
```

The first packet **seeds** the mean and sets the variance to zero, and the EMA
then learns at α = 0.05. After six samples the first one still carries
0.95⁵ ≈ **77 %** of the weight. So `mean: 1466.2` does not say "this gate
normally hears 1466 km" — it says "**the first packet it happened to hear was
about 1466 km**". And `sigma: 0` does not say the samples agree; it says the
variance has barely moved off its zero seed.

We do ship `established: false`, and every reading noticed it and said the
baseline was immature. Then all four used the numbers anyway — computing
"only 34.4 km above the mean", inferring six identical measurements. That is
not a model failing to read a flag. **We labelled an EMA `mean_km` and
`sigma_km` and handed it to people whose job is to reason from statistics.**

**Earns, and it is small:** when `established` is false, do not emit `mean_km`
and `sigma_km` under those names. Emit the seed distance and the sample count,
say plainly that the figure is the first observation decayed at α = 0.05, and
let the absolute 300 km floor be the only stated basis for the decision —
which it already is, since the statistical test is skipped entirely below
`PROP_MIN_SAMPLES`.

Note this pairs with F-16: the baseline is in-memory and resets on restart, so
"6 samples" also means "6 since the last restart", not "6 ever".

**Closed: v3.2.15.** Below `PROP_MIN_SAMPLES` the bundle no longer contains a
`mean_km` or a `sigma_km` at all. The figure is still given, because it is the
only thing known about the gate, but under `ema_km` — a name that cannot be
mistaken for a statistic — alongside `ema_alpha`, a `first_sample_weight`, and
a note that says in plain words what it is and what not to do with it:

```json
"ema_km": 1466.2, "ema_alpha": 0.05, "first_sample_weight": 0.774,
"note": "... 77% of it is still that first observation — read it as
         'roughly what this gate first heard', not as this gate's normal,
         and do not compute how far a link sits above or below it.
         This link was judged by the 300 km floor alone."
```

Stating the weight was the useful part. "77 % of this number is one packet"
ends the question in a way "established: false" plainly did not — all four
readings saw that flag, said the baseline was immature, and then computed with
the numbers regardless.

An established gate is unchanged: it keeps `mean_km`, `sigma_km` and the real
threshold, because there it genuinely has them.

### F-2026-08-13-23 — a gate that is almost always anomalous is probably misplaced, not remarkable
**Source:** four consecutive readings, gate STN030-5 · **Verdict:** our fault

The fourth reading of the same gate makes the arithmetic speak. `STN030-5`
reports `samples: 6` in every one of them — six links ever measured — while
those four readings are themselves four anomalous links through it:

```
STN032-1   1080.5 km      STN033-1     997.8 km
STN007-9  2131.9 km      STN007-9  2077.8 km
```

**Four of its six links are anomalies.** That is not how a receiver behaves. A
real igate hears mostly nearby stations with a long thin tail; one where most
of what it ever measured cleared 300 km is not a remarkable receiver, it is a
suspect one.

*(Corrected after F-24: this entry first offered the 2043 km mean as further
evidence that the gate "always hears far". It is not evidence of that — the
mean is an EMA seeded on the gate's first packet. The anomaly count carries
this finding on its own; the mean carries nothing.)*

The simplest explanation is that **the gate's own position is wrong**. A
misplaced receiver manufactures a long distance for every station it hears,
systematically and repeatably — which also explains why the same sender
produces 2131.9 km and 2077.8 km on separate packets: the sender is moving
normally, the fixed error is at the other end.

Our caveat says positions are self-reported and unverified, but every reading
so far has taken that to mean the *sender's* position — including the models,
which reasoned about a sender GPS fault four times running. A wrong gate
position is worse: it corrupts every link that gate ever produces, and each one
arrives looking like an independent discovery.

**Earns, and it is cheap because the numbers already exist:** carry the gate's
anomalous fraction in the bundle — links measured, of which anomalous — and say
plainly what a high fraction means. A gate at four in six should read as a
warning about the gate, not as four findings. The same number is worth using
internally: a gate above some fraction is a candidate for exclusion rather than
a source of openings.

**Note how this interacts with F-22.** Grouping openings by receiving gate is
right, but a misplaced gate would then generate apparent openings from every
sender it hears. The two must ship together: group by gate, and disqualify
gates whose anomalous fraction says they are the problem.

### F-2026-08-13-22 — the opening rule groups by midpoint, so it misses the clearest openings
**Source:** three consecutive readings, gate STN030-5 · **Verdict:** our fault

```
STN032-1   -> STN030-5   1080.5 km   opening: null
STN033-1    -> STN030-5    997.8 km   opening: null
STN007-9  -> STN030-5   2131.9 km   opening: null
```

Three distinct senders, one receiver, all three anomalous, none of them an
opening. The gate's baseline reads `samples: 6, mean 2043.4` identically in all
three, which rules out the exports being spread over time — these links belong
to the same window.

Two or more distinct senders is precisely the opening condition. The reason it
never fires is that `_prop_watch` groups links by the Maidenhead field of each
link's **midpoint**. Senders at 998, 1080 and 2132 km from one gate, lying in
whatever directions they lie, have midpoints hundreds of kilometres apart and
land in different fields. So they are never counted together.

**The rule misses the clearest possible evidence of an opening.** One receiver
suddenly hearing several distant, unrelated senders is a stronger signal than
several links whose midpoints happen to coincide — the midpoints are a
geometric artefact, the shared receiver is a physical fact. The rule was
written to defend against a single bad GPS faking a distance, and grouping by
receiver defends against that just as well: one misconfigured sender cannot
manufacture three different callsigns.

**Earns:** group by receiving gate as well as by midpoint field. An opening
should be raised when either two distinct senders share a midpoint field, or
two distinct senders reach the same gate, inside the window. Both are "two
independent observations of the same condition", which is what the rule is
actually for.

**Check first, cheaply:** how many gates have had 2+ distinct senders with
anomalous links inside 30 minutes, and how many of those produced a recorded
opening? If the first number is much larger than the second, this is confirmed
and sized in one query. It also explains part of F-09 — some of those
`opening: null` answers are not lookup failures at all, but openings the rule
declined to see.

### F-2026-08-13-21 — one outlier blinds a gate: `mean + 4σ` defeats itself
**Source:** external reading, propagation link STN034-7 → STN035-10 · **Verdict:** our fault

```
gate_baseline : mean 274.6 km,  sigma 839.2 km,  threshold 3631.5 km
link          : 3369.6 km
```

σ is **three times the mean**, and the threshold that falls out of
`max(3*mean, mean + 4*sigma)` is 274.6 + 3356.8 = 3631.4 km. So for this gate
nothing under 3,631 km can ever be flagged — not even a link at twelve times
its own mean. The reader put it exactly right: *practically extraordinary, yes;
anomalous by this rule, no.*

The mechanism is worse than the caveat we already ship. That caveat says a
permanently unusual gate "slowly becomes its own normal and stops being
flagged". This is not slow. With EMA variance at alpha 0.05, a single large
outlier lifts σ far enough to push the threshold up by thousands of kilometres
**immediately**, and every genuine opening the gate sees afterwards falls under
it. The rule that is supposed to find outliers is disarmed by the first one it
meets.

That the link is in the bundle at all means it was flagged on some other basis
— the absolute floor while the gate was still unestablished, or a baseline
that has since moved. Which one is unanswerable today, and that is **F-16**:
the numbers shown are not the numbers that decided. The two findings should be
fixed together, because F-16's recorded-at-flag-time values are also what would
let anyone measure how often this blinding happens.

**Earns:** a distance baseline needs a statistic that one outlier cannot
capture. Options worth measuring before choosing — median with MAD instead of
mean with σ, a cap on how far σ may exceed the mean, or working in log
distance, where the spread of RF path lengths is better behaved. All are
detection changes and none should be picked without the data F-16 unlocks.

**Also, a second instance of F-18.** `STN034-7` carries a Spanish prefix while
reporting a mid-Atlantic position, gated to eastern Spain. The reader gave the
physical path 55% — appropriately low, since 3,369 km of terrestrial VHF is
not a thing. A stale or wrong position explains it far more comfortably, and a
prefix-versus-position field would have said so outright.

### F-2026-08-13-20 — the detector counts callsigns, not sites
**Source:** ChatGPT, Gemini and DeepSeek independently, silence cell LN04 · **Verdict:** our fault

All three noticed the same thing, unprompted, and it is a detection defect
rather than a presentation one:

```
STN036     44.61267, 40.06567
STN036-D   44.61267, 40.06567   gate_of -> STN036
STN036-Y   44.61267, 40.06567   gate_of -> STN036
STN037-10 (elsewhere in the cell, different untracked gate)
```

Three of the four "silent stations" are one physical site with three SSIDs.
ChatGPT: *"those four are not four independent radio sites"*. So "4 of 5
silent, ratio 0.8" is really **two sites**, and `min_silent = 3` was satisfied
by a single operator's equipment.

This matters beyond one cell. The threshold exists to stop one igate or one
power strip raising a regional alarm — and a multi-SSID site walks straight
through it. In a small cell it also inflates the ratio enough to clear 0.5 on
its own. **It is very likely a large part of F-17**: cells that alert forever
because one chronically quiet site is counted three times.

**Earns:** count *sites*, not callsigns. Deduplicate by position — identical or
near-identical coordinates are one installation — for both `silent` and
`baseline`, and say in the bundle how many distinct sites the numbers
represent. Position rather than base callsign, because one operator may
legitimately run a home igate and a mobile in the same cell, and those are two
real sensors.

**Not a same-day change.** This alters what the detector counts, so it needs
its own measurement first, and the measurement is cheap: how many alerting
cells shrink below `min_silent` once co-located callsigns collapse to one? That
number decides whether this is a tidy-up or the main story behind F-17. Run it
before writing anything.

**A second observation from a later reading of the same cell**, and it may be a
finding of its own. `STN036-D` and `STN036-Y` are absent in **305 of 305**
snapshots — not merely often, but *every single time a snapshot was taken*.
Yet they qualify for the baseline, which requires at least five packets and a
sighting inside the last 24 hours.

A station that has never once been present at snapshot time is not a sensor;
it is noise with standing. Either it beacons so rarely that its smoothed
interval misrepresents it, or it beacons in bursts that the sampling always
misses. Either way, counting it in `baseline` inflates the denominator and
counting it in `silent` inflates the numerator, at the same time. Worth
measuring alongside the co-location question: how many baseline members have
never appeared as present in any stored snapshot?

**Also recorded: v3.2.12 is working in production.** The gate attribution let
all three models reach a specific, correct answer — a single site's igate down
for 19.5 hours — where the same shape of cell previously read as a regional
outage. And the note itself now carries the history: *"[igate_failure/high] All
silent stations share a single silent igate, and their chronic absence across
all snapshots indicates the igate is persistently down"*. That sentence is F-11
and F-13 working together in a real notification.

### F-2026-08-13-19 — repeated clicks stack, and a stale request still fires
**Source:** operator, propagation popup · **Verdict:** our fault
**Severity raised the same day: this can wedge the page, not merely annoy.**

Second report, cell LN04: copies and downloads all failed, and then *the page
would not even reload*. Checked from the server at that point — service active,
load 0.62, `/api/info` 23 ms, `/` 4 ms, `/api/silence/evidence?cell=LN04` 575 ms
and HTTP 200, with the operator's own LN04 requests logged as 200. The server
was fine; the tab was not.

Stacked clicks leave several unresolved promises handed to
`navigator.clipboard.write`, and a browser holding those can stop responding to
the page — including a reload. So this is not cosmetic queueing: it is a path
from "clicked twice" to "the interface is unusable".

**And worse than first written: closing the tab did not clear it. Restarting
Chrome did.**

That places the wedge above the page. My first guess was the **service worker**
— per origin, outlives the tab, in the path of every shell request.

**That guess was wrong, and the operator disproved it during an actual
freeze.** `chrome://serviceworker-internals`, captured mid-wedge, for both
registrations:

```
Installation Status : ACTIVATED
Running Status      : STOPPED
Renderer process ID : 0
```

`STOPPED` is the normal idle state. A worker holding something would be
`RUNNING` with a live renderer process. The service worker is not the culprit.

**Better hypothesis, and it fits every observation:** Chrome keeps one HTTP/2
session per origin and holds it open for reuse across tabs. Requests that are
never settled *and never aborted* occupy concurrent streams on that session.
Fill them and every new request to that origin queues client-side — including a
page load, including from a fresh tab — while other sites remain fine because
the pool is per origin.

**Corrected again: it also clears on its own.** A later freeze recovered with
no tab closed and no browser restart. So the earlier "only a browser restart
fixed it" was the restart coinciding with the drain, or short-cutting it. That
fits stream exhaustion better than anything permanent: the hung requests
eventually time out, their streams are released, and the origin becomes usable
again. The lockout is temporary — which lowers the alarm without changing the
verdict, because a monitoring page that locks the operator out for minutes at a
time is still not acceptable.

**Confirmed: the freeze lasted two to three minutes** — the time the operator
spent opening `serviceworker-internals` and reporting it — and the page was
working again on return. That is the drain of ordinary request timeouts, and it
completes the picture: nothing is permanently stuck, a batch of un-aborted
requests saturates the origin's connection and the browser recovers once they
expire. Diagnosis closed; the fix stands as the guard plus `AbortController`.

It also explains the thing that puzzled me: during the freeze the server was
measurably healthy and the access log quiet, because the requests **were never
being sent**. That is directly checkable next time at no cost: if the Apache
log shows nothing from the operator's address while the page is frozen, the
queueing is client-side and this is confirmed.

**This changes the fix.** A sequence token that ignores a stale result is not
enough — ignoring a response leaves its stream open. The request has to be
genuinely cancelled with an `AbortController`, so the stream is released. The
in-flight guard prevents the pile-up; the abort clears what is already there.

The consequence stands regardless of which component holds the lock: **a
monitoring page whose recovery step is "restart your browser" is not
acceptable**, and this is now the first thing to fix, ahead of everything.

It also changes the shape of the fix. An in-flight guard in the page is
necessary but may not be sufficient: the guard must stop the situation
arising, because there is no cheap recovery once it has. Worth reviewing at the
same time whether the service worker's navigate handler can be left holding a
promise that never settles — its fallback races a 6 s timeout and then returns
`net`, which is exactly a promise that may never settle.

Reported: repeated copy attempts on one line, plus one download, and then the
last attempt copied successfully *and* performed the earlier download at the
same moment.

Nothing is cancelled or superseded. Every click starts work that will complete
eventually, and each completion performs its side effect regardless of how
stale it has become — so a slow moment queues them and they all land together.
The prefetch helps the common case and does nothing for this one, because the
single prefetch slot is consumed by the first click and every later click
issues its own request.

**Closed: v3.2.14.** Three parts, and none of them is optional:

- **An in-flight guard.** One evidence export at a time, page-wide. A second
  click does not start a second request — it says so instead, rate-limited so
  six fast clicks produce one toast rather than six.
- **A real abort.** `AbortController` on the export, with a 20 s deadline that
  cancels rather than merely ignores. Ignoring a response leaves its stream
  open, which is the whole mechanism of this finding.
- **Visible state on the clicked link.** This is the part that actually stops
  the clicking, and the reason the other two were needed: the link sat
  unchanged for six seconds while it was already working, so clicking again was
  the only reasonable thing for the operator to do.

The service-worker question this entry raised was real and is fixed in the same
release: the navigate handler's 6 s race left the losing `fetch` running, so
the shell request kept a stream too. It is now aborted — but only once the
cached shell is in hand, since with nothing cached that request is still the
only way to answer.

**Tested against the earlier mistake of stubbing the unit under test.** Only
the boundaries were replaced (`fetch`, the file save, the toast); `evExport`
itself ran. Verified: a second and third click while busy issue no request and
raise exactly one toast; the busy class, `aria-busy` and the `progress` cursor
appear and are cleared; the guard is reusable immediately afterwards; and a
request that never answers is abandoned at 20 s, releasing the guard and
reporting the timeout in the operator's own language rather than a generic
error. The 20 s case was allowed to run in real time rather than shortened,
because the timer firing is the part that releases the stream.

**One thing this does not do:** it prevents the page from *creating* the
condition, it does not repair a session already saturated by something else.
That is the right scope — the pile-up was ours to cause and ours to stop.

**Earns, one change closing two things:**

- an in-flight guard per action, so a second click while one is running does
  not start another;
- a sequence token, so only the newest request's completion is honoured and a
  stale one quietly does nothing;
- the button reporting its own state — "Copying…" then the outcome — which is
  **F-15 item 3**, still open, and which makes the guard visible instead of
  mysterious. A disabled-looking button explains itself; a click that does
  nothing does not.

### F-2026-08-13-18 — the callsign says one country, the position says another
**Source:** Gemini (inferred), propagation link STN038-8 → STN039-12 · **Verdict:** a field we could add

Three models read the same link. Two concluded the RF path was "plausible but
unverifiable"; one went further and noticed something checkable:

> The callsign prefix `HB9` belongs to Switzerland. However, the self-reported
> sender coordinates (55.73° N, 10.05° E) place `STN038-8` in Denmark.

The gate is in central Finland. A 1,265 km terrestrial VHF path is
extraordinary; a misconfigured or stale position is ordinary. Every propagation
bundle carries the caveat that a wrong position produces a wrong distance and
the station will not know it — and here was a way to actually test it, which we
did not offer.

**Earns:** derive the country from the callsign prefix (ITU allocations are a
fixed table) and from the reported position, and state both. When they disagree,
say so plainly in the bundle.

**Important limit, and it must ship with the field:** a mismatch is not proof of
error. Amateurs legitimately operate portable and mobile abroad, and that is
exactly the sort of nuance an outside reader will not supply for itself. The
field should read as "prefix allocated to Switzerland, position in Denmark —
consistent with portable operation abroad, or with a stale position", not as an
accusation. Getting that wording wrong would repeat F-14: a fact stated without
closing the inference it invites.

### F-2026-08-13-17 — an alert should mean a change; ours means a state
**Source:** ChatGPT, Gemini and DeepSeek independently, silence cell OM72 · **Verdict:** our fault
**This outranks the rest of package B. It is F-04 arriving with its answer attached.**

Three unrelated models, given the same bundle under the new three-question
prompt, reached the same verdict without being led there. ChatGPT put it most
sharply:

> the strongest signal in the dataset is actually a persistent
> detector-selection bias toward chronically quiet stations

OM72 has **494 stored snapshots and all 494 are alerting**. The cell has been
in alert state for its entire recorded history. The same calls recur —
STN040-6 in 429 of them, STN041-15 in 423, STN042-11 in 421 — with onsets
scattered across tens of hours and no shared gate.

Our `alert` flag answers "does this cell currently satisfy min_silent and
min_ratio". It does not answer "has anything changed", and those are different
questions. A cell whose normal condition satisfies the rule alerts forever, and
the operator is notified about a state rather than an event. The `context`
block added in v3.2.12 lets a reader *notice* this — all three quoted it — but
noticing is not the same as the detector being right.

This is the third watch scenario written into [NEXT.md](NEXT.md), and it
arrived within a day: not "shared_gate climbing" but "cells still alerting
forever, and the alert itself is the artefact".

**Replicated, then measured.** A second cell, OL44, produced the same verdict
from the same three models — 211 of 211 snapshots alerting, four chronically
quiet stations across three untracked gates, no common onset. Six readings,
two cells, unanimous. So it was worth sizing:

```
alerting cells right now                    : 16
  alerting in EVERY stored snapshot         : 16   (100%)
  mixed history                             :  0
  no stored history yet                     :  0

across all 626 cells ever recorded          : 396 always-alerting (63%)
```

Not one cell alerting at that moment represented a change. The alert stream, as
it stands, does not report events at all — it reports membership of the set of
chronically quiet cells, continuously. That is a stronger statement than the
models made, and it is measured rather than inferred.

It also settles the option choice below. Option 1 would suppress *every*
current alert, which is itself the finding stated a different way. Option 3 is
plainly the correct long-term answer, but 63% of all recorded cells are
permanently alerting, so adopting it silences most of the map — a genuine
product decision about what this feature is for, not a bug fix.

**Earns, and this needs the user's judgement before any code:** an alert should
require a *change* — a cell entering the state, or worsening materially — not
merely being in it. Options, in rough order of intrusiveness:

1. Keep detection exactly as it is, and suppress *notification* for a cell that
   has been alerting continuously for N snapshots. Cheapest, reversible, and
   changes nothing about what the map shows.
2. Mark chronic cells in the payload (`chronic: true` plus how long) so the
   map, the alert list and the note can all say "ongoing, not new".
3. Change what `alert` means. Most correct, most disruptive — it touches the
   map, the history table's meaning and every stored snapshot's comparability.

Option 1 or 2 first. Option 3 is a detection change and would need its own
evidence, which is the mistake this project has already paid for once.

**Also recorded: the v3.2.13 text changes worked.** All three models answered
the three questions separately and gave *decreasing* confidence as the question
narrowed — the shape the split was meant to produce. And none repeated the
rain-shower inference; DeepSeek, which made exactly that mistake two days
earlier, did not mention weather at all. A caveat that closes the inference
behaves differently from one that names the source.

### F-2026-08-13-16 — the gate baseline in the bundle is not the one the decision was made against
**Source:** ChatGPT, propagation link STN043-2 → STN044-10 · **Verdict:** our fault
**Fix this with F-03: they need the same field.**

```
gate_baseline : samples 28, established true, mean 727.3, sigma 679.6,
                threshold 3445.8 km
link          : 870.5 km
```

The reader's verdict: *"the link is not even anomalous relative to this gate's
own baseline"* — and it is right. 870 km is nowhere near a 3446 km threshold.

So why was it flagged? Because the numbers shown are the baseline **after** the
link, and after the twenty-seven others that followed it. The decision used the
pre-update baseline — the code says so explicitly, and folds the outlier in
only afterwards so it cannot mask itself — but that value is never stored, so
the bundle reports today's.

The result is evidence that contradicts itself. A careful reader concludes the
link should not have been flagged, and is correct about the numbers in front of
them while being wrong about what happened. Our own caveat describes the drift
and the numbers are still presented as though they were the grounds.

**Earns:** record the gate's `samples`, `mean`, `sigma` and threshold **as they
stood at flag time**, on the link, and show both in the bundle — judged
against, and as it stands now. The gap between them is itself the interesting
part: it is the caveat made visible instead of merely asserted.

**Note the overlap.** F-03 is blocked on exactly this field: the calibration
question is how many anomalies came from gates with no usable baseline, which
cannot be counted without the sample count at flag time. One change closes
both, and neither is urgent enough to rush.

### F-2026-08-13-14 — a caveat that is read and then reasoned past is not strong enough  (distribution field ✅ v3.2.12; caveat wording still open)
**Source:** three models on silence cell OM73 (Henan) · **Verdict:** our fault, cheap

Same bundle, three readings. ChatGPT (~95%) and Gemini (85–90%) both opened
with `cell_history` — **567 of 567 snapshots alerting** across roughly two
weeks, with `STN045-8` alone silent in 511 of them — and correctly called it
chronic non-visibility. DeepSeek (82%) said severe weather, and never mentioned
`cell_history` at all. A storm does not last a fortnight.

Two things it got wrong, and they are different in kind.

**The one to fix.** Four of the five silent stations carry the `rain-shower`
symbol. DeepSeek quoted our caveat that the type comes from the operator's
symbol choice, and then reasoned past it: *"it is still a meaningful signal —
these operators have deliberately set their equipment to report rain, strongly
implying that precipitation is actively occurring."*

It does not. The symbol is a **static configuration**, chosen once when the
station was set up. It does not change with the weather, and a rain-cloud icon
says nothing about whether it is raining now. Our caveat says where the field
comes from but never says the field is *fixed*, and that gap is exactly the
one a reader walks through.

**Earns:** say it outright — *"the symbol is a fixed setting chosen when the
station was configured; it does not change with conditions and reports nothing
about the current weather."* A caveat has to close the inference, not just name
the source.

**The one to leave alone.** It also built a west-to-east storm track from the
onset times. Checked against the data, that trend is *partly real* — four of
five fit, one steps westward — and one duration was misread (STN046-11 is 6.6 h
silent, not the 4.1 h quoted). But the pattern being real does not matter here,
because the fourteen-day history makes any single-event explanation impossible.
The failure is not seeing a pattern; it is not looking at the field that made
the pattern irrelevant.

**Also earns, separately:** the reader should not have to scan 567 rows to
learn that this cell always looks like this. In this bundle `peak` equals the
*current* state — 5 of 8, ratio 0.62 — and every snapshot is alerting. One
field placing the current ratio inside the cell's own distribution would say
"this is unremarkable for this cell" in a single number.

**Worth recording as validation:** `cell_history` was added in v3.2.5 for
exactly this. The two readers who used it were right; the one who skipped it
was wrong. The field is doing its job for readers who read it, which is all a
field can do.

### F-2026-08-13-13 — the decisive fact is missing from the bundle, and the classifier reads its absence as an outage  ✅ v3.2.12
**Source:** ChatGPT, silence cell KO84 (Tula/Kaluga) · **Verdict:** our fault
**This is the one to fix first.**

Eight stations, up to 100 km apart, last heard within **nine seconds** of each
other. Both external readers inferred "a shared dependency" from that timing.
They were right, and the server knew the answer exactly:

```
CALL        LAST GATE     LAST SEEN
STN047-1       STN048         20:40:11
STN047-2       STN048         20:40:11
STN048-11    STN048         20:40:03
STN048-12    STN048         20:40:04
STN048-13    STN048         20:40:05
STN048-9     STN048         20:40:02
STN049-1     STN048         20:40:06
STN050-1      STN048         20:40:07

distinct gates among the eight: {'STN048': 8}
gate STN048: NOT TRACKED in the registry
```

All eight arrive through one igate. And the same operator's `STN048-10` was
**still on the air** 444 seconds earlier through a different gate
(`T2CSNGRAD`). One path died; the region did not. A single row of data
falsifies the power-outage reading, and it is not in the bundle.

**Then the classifier makes it worse.** The igate discriminator asks:

```python
if gate_active(only_gate) is False:
    cause = "igate"
```

`gate_active()` returns `None` when the gate is not in the registry, and
`None is False` is false — so "I cannot confirm the gate is down" falls through
to `cause: "outage"`, the more alarming of the two. An untracked igate is not
an edge case: most igates never beacon their own position, so the common case
lands in the wrong bucket.

Four layers each made it worse than the last:

1. the bundle omits the gate attribution — the fact that settles it
2. the classifier cannot prove the gate failed, so it says `outage`
3. the AI note promotes that to *"regional power or infrastructure outage"* at
   **high** confidence
4. that note is what goes out over Telegram and email as an alert

And the cell has looked like this for about two weeks (F-11), so the operator
may have been alerted repeatedly to a regional power failure that is one
igate's internet connection.

**Earns:**
- put `gate_of` in the bundle — which stations came through which gate, and
  whether each gate is tracked and when it was last heard;
- give the untracked case its own cause instead of `outage`. All silent
  stations sharing one gate is strong evidence of a shared-path failure
  whether or not that gate can be seen; "one shared gate, not trackable" is
  both more accurate and less alarming than "regional outage".

### F-2026-08-13-11 — the AI note is written without the cell's history  ✅ v3.2.12
**Source:** ChatGPT, KO84 · **Verdict:** our fault

The note read *"[power_outage/high] Multiple igates and stations in the same
grid cell went silent simultaneously, suggesting a regional power or
infrastructure outage."* The same bundle's `cell_history` shows the same eight
callsigns in 13 of 13 snapshots spanning roughly two weeks.

`_assess_silence()` builds its prompt from the current frame only — cell,
counts, ratio, cause, silent callsigns, minutes since, cell context and quake
context. No history. So a chronic condition is diagnosed as a fresh event every
time it is assessed, and at **high** confidence.

Note the contrast with F-01: there, "simultaneously" was wrong because the
onsets were spread over 11 hours. Here the word is *right* — nine seconds — and
the conclusion is still wrong, because the missing axis is the other end of
time. Both fixes are the same shape: let the note see what it is asserting
about.

**Also:** the note contradicts the file it travels in. The caveats say *"No
APRS signal is a weak welfare signal, not a confirmed emergency"*, while the
note asserts a regional power outage at high confidence. A reader has to
decide which of our own two voices to believe.

**Earns:** pass the history summary into the assessment prompt, and require the
note to describe what it measured rather than name a cause it cannot see. The
distinction ChatGPT drew is the one to adopt: *the stations are unreachable* is
observed; *the power is out* is a hypothesis.

### F-2026-08-13-12 — a blind pass leaves a fingerprint
**Source:** running the two-pass method · **Verdict:** our fault, cheap

The method says to blank `assessment.note` before the first pass. Blanking only
the note leaves `"provider": "deepseek"` beside it, which still tells the
reader an assessment existed, was withheld, and whose it was. My instruction
was incomplete, and following it produced a bundle that looked — to me, for
several minutes — like a bug in our own code.

**Earns:** a `?blind=1` parameter that omits the whole `assessment` block
server-side, and a "copy blind" option beside the existing copy action, so the
pass never depends on hand-editing JSON. Until then: blank the entire block,
not just the note.

### F-2026-08-12-09 — `opening: null` says "not part of an opening" when it means "I did not look far enough back"
**Source:** ChatGPT, propagation link STN051-10 → STN052-3 · **Verdict:** our fault

The reading was clean — no invention, correct arithmetic, and it refused to
call an opening on one sender. Its closing line asked for exactly the thing
that would change its mind: *another independent sender in the same field
within 30 minutes*.

That data existed and the bundle did not carry it.

- An IM opening **was** recorded at 20:25 with senders `STN051` and `STN053` —
  the same sender as the exported link.
- A stored event containing that exact `STN051-10 → STN052-3` link exists at
  ts 1786562388. The exported link is ts 1786569244, **1.9 hours later**.
  `find_prop_event` searches ±1 hour, missed it, and reported `opening: null`.
- At the time of export, field IM held **9 anomalous links from 5 distinct
  senders** in the preceding 30 minutes. The opening was still running.

The cause is structural: one event row is written per episode, because
`_prop_active` suppresses re-alerting — but links keep arriving for hours
afterwards. Every link after the first hour of an episode reports "no opening".

And the field is ambiguous even when it works. `opening: null` currently means
"no recorded event containing this exact link within ±1 h", which a reader
takes as "this was not part of an opening". Those are different claims.

**Earns, as one change to the propagation bundle:**

1. **Live field context**, present whether or not a stored event matched: the
   other anomalous links in the same Maidenhead field within the opening
   window, and the count of distinct senders. For this link that would have
   read "9 links, 5 senders" and inverted the reader's conclusion.
2. **Repeat observations of the same sender→gate pair.** Measured on the live
   feed: 5 of 46 pairs appear more than once, at *identical* distances, spread
   over 5–9 minutes. Two packets making the same path is direct evidence
   against a one-off GPS fault — the exact doubt the caveats raise and then
   leave unanswered.
3. **Three states instead of one**: a recorded event exists / the rule is met
   right now but no event was written / genuinely a single sender.

Belongs in the same batch as F-03: both need the same part of the propagation
data, and neither should be rushed.

**A live instance to check when this is worked.** Two consecutive readings
covered the same gate, `STN030-5`, reached by **two different senders** —
`STN032-1` at 1080.5 km and `STN033-1` at 997.8 km. Both were flagged anomalous;
both reported `opening: null`. Two distinct senders is exactly what the opening
rule asks for, so either their link midpoints fell in different Maidenhead
fields (the rule genuinely unmet, and the bundle should say which field each
one landed in), or this is F-09 again — an opening that exists and is not being
found. Worth resolving with a real pair rather than a hypothetical.

**A smaller oddity, noted in passing.** The gate reported `samples: 6` and
`mean 2043.4` in *both* readings, unchanged, despite a second link having been
gated between them. Either the two exports were taken close enough together
that the second link had not yet been folded in, or the baseline is not
advancing the way the code suggests. Cheap to settle once F-16 records the
values at flag time, and worth a glance then.

### F-2026-08-12-10 — the export prompt asks one question where there are three
**Source:** ChatGPT, same link · **Verdict:** our fault, cheap

The prompt shipped in `prop_prompt` asks whether the link "indicates a genuine
propagation opening and how confident you are" — one verdict. ChatGPT split it
on its own into three, and the three answers differed:

| question | its answer |
|---|---|
| is the link anomalous for this gate? | strong |
| is it an opening? | insufficient |
| was the RF path physically real? | uncertain — positions are unverified |

Collapsing those into one number loses the part an operator can act on. The
same applies to the silence prompt: *is this cluster real* and *is the cause
what the note says* are separate questions.

**Earns:** ask for the three separately in the prompt text. No code beyond the
i18n strings.

### F-2026-08-12-03 — propagation thresholds have never been calibrated
**Source:** carried from the 2026-07 backlog · **Verdict:** open work, data now ready

`PROP_MIN_KM`, `PROP_MIN_SAMPLES = 20` and the `max(3*mean, mean+4*sigma)` rule
were set by judgement, with a note to calibrate once real data existed. It
exists now: 7278 links measured, 71 anomalous, 2476 gates with baselines, and a
full distance histogram.

The question to answer with it: **how many of the 71 anomalies came from gates
below the 20-sample threshold?** With 2476 gates, most cannot have 20 samples,
so the absolute-floor branch may be producing the bulk of the output. F-02 is
the same gap seen from the reader's side.

**A strong hint arrived before the measurement.** Four consecutive propagation
bundles read by outside models showed gate sample counts of **4, 5, 6 and 12**
— every one below the threshold of 20, every one `established: false`. In all
four, what flagged the link was the absolute floor, not the statistical test.
The models said so themselves each time: *"the anomaly classification comes
from insufficient baseline data, not from exceeding the gate's normal distance
distribution."*

Four is not a measurement, but it points hard at the answer being "most of
them", which would mean the per-gate statistic is decorative in practice and
`PROP_MIN_KM` is doing the real work. If that holds, the honest options are to
lower `gate_min_samples` to something a gate can actually reach, or to stop
pretending the statistical branch is the primary rule.

**Blocked on one missing field.** Gate baselines live in memory only, and
nothing is written down when a link is flagged, so the question cannot be
answered from what is stored today — only the histogram, the totals and the
recorded openings survive. The preparation is to record the gate's `samples`
and `established` on each anomalous link at the moment it is flagged. That
changes no behaviour; it only makes the count possible. Then wait a few days
and the answer falls out on its own.

### F-2026-08-12-04 — silence thresholds have never been calibrated either
**Source:** security audit, 2026-08-12 · **Verdict:** open work, data now ready

`min_silent = 3`, `min_ratio = 0.5` are untouched since they were written. In a
live sample, 11 of 41 alerting cells were 3–4 station cells, where "3 of 3
silent" can be one igate or one power strip. There are now 14 days of
`silence_history` to measure against.

---

### F-2026-08-16-01 — the bundle's gate baseline is created by the event it is used to judge

An outside reading of `STN034-7 ⇄ STN054-10` (538.2 km) reasoned carefully and
reached a confident verdict from numbers the link itself had written.

The popup said **5382.0× its usual reach**. The bundle in the same request said
the gate's mean was 27.0 km, σ 120.3, threshold 508.3 — so the reader concluded
"exceeds the gate-specific threshold by 6%, very strongly anomalous, 99%".
538.2 / 27.0 is 19.9, not 5382. Two numbers, one system, no way to tell which
is the baseline.

Asking the live API settled it in one read:

| | samples | mean | threshold |
|---|---|---|---|
| `at_flag` — what the decision used | **40** | 0.1 km | not carried |
| `gate_baseline` — what the bundle published | **41** | 27.0 km | 508.3 km |

**41 = 40 + 1, and the extra sample is this link.** The EMA confirms it exactly:
`0.95 × 0.1 + 0.05 × 538.2 = 27.0`. The baseline offered as "this gate's own
history" did not exist until the event arrived, and the threshold it implies
was manufactured by the thing being measured. The reader was not careless; the
file handed it a circle.

**Two faults, both the file's.**

**a. `gate_baseline` is read at export time.** This is F-2026-08-13's problem
in a second path. The *link* record was given `at_flag` so its baseline would
be the flag-time one; the evidence bundle's `gate_baseline` block was left
reading live and nobody checked it. A fix applied to one route is not a fix.

**b. "N× its usual reach" divides by a number that hugs zero.** The denominator
is an EMA (α = 0.05) of the gate's link distances. A gate that mostly hears
stations beside it sits at ~0.1 km, so any real link yields a four-digit
multiplier. 5382× measures how near zero the denominator is, not how unusual
the link is — the neighbouring gate `STN035-10`, ema 0.2, would have shown
2696× for the same 539 km. **Two adjacent gates, one event, a factor of two
between the headlines.**

There is a third, quieter consequence. The flag test is
`max(3 × mean, mean + 4σ)`; on a near-zero mean the σ term decides, and σ is an
EMA of squared deviations, equally contaminated. `at_flag` carries neither σ nor
the threshold, so the bundle **cannot** show what the decision actually compared
against, only what the numbers became afterwards.

| change |
|---|
| `at_flag` carries σ and the threshold as well — the decision's full triple |
| `gate_baseline` reports the flag-time state, or is renamed to say plainly that it is the after state and the flag-time one is printed beside it |
| the popup's multiplier is taken against the **threshold**, not the EMA: *"1.06× the threshold it had to beat"*. A threshold denominator cannot approach zero, and the figure becomes comparable between gates |

The third item was proposed a day earlier on aesthetic grounds — that offering
the mean-ratio prominently and the threshold as a bare number anchors readers on
the more dramatic framing. It now has a measured defect behind it rather than a
preference.

**Not the model's fault.** It separated anomalous / opening / proven-path
correctly, labelled the physical path unverified, and only trusted the one
number the file presented as authoritative.

**✅ Fixed in v3.2.81, 2026-08-22.** All three changes shipped together, plus
one the fix uncovered (F-2026-08-22-01 below).

`at_flag` now carries `sigma_km`, `threshold_km`, `gate_bar_km` and
`times_threshold`. `gate_baseline` in the bundle is built from those and from
nothing else — it never touches the current gate statistics — and the live
figure is published beside it as `gate_baseline_now`, named for what it is.
The popup divides by the threshold, which folds the 300 km floor in and so can
never approach zero.

**The measured drift was worse than this entry recorded.** Written from one
link where the gap was a single sample, and one EMA step explained it exactly.
Across twelve links on 2026-08-21 the gap ran **1 to 21 samples**, and on
2026-08-22 **1 to 29** — the busier the gate, the further the published
baseline sits from the one the decision used. Same circle, wider.

**What made the fix safe to make was the check, not the reasoning.** A wrong
baseline looks exactly like a right one, and the fix touches `station_db.py`'s
hot path. `tools/check_prop_bundle.py` was written first and failing, and it
caught two things the code review would not have:

1. the check's own multiplier assertion was a **proxy** — it read `at_flag.ema_km`
   and assumed that was the denominator, so the fix would have had to move the
   goalposts to pass. It now reads the published multiplier and its named
   denominator instead, which is strictly more than it asserted before.
2. assertion 2 has a blind spot: on a quiet gate the flag-time and export-time
   sample counts are equal, so a bundle that silently went back to the live
   baseline would pass **by luck**. The flag-time block must now declare
   `read_at: "flag time"`.

---

## Closed

### F-2026-08-12-05 — a bundle with no history invites an invented history
**Source:** Gemini, silence cell FJ13 (Colombia) · **Verdict:** our fault
**Closed:** v3.2.5

Told after the fact that the station was the last one still down from a cluster
outage, Gemini abandoned a correct answer and manufactured support for the new
one: that the other six had recovered, that a quake had struck and the USGS feed
was lagging, that a mountain-top site had exhausted its batteries. None of it
was in the file. Its confidence rose from 90% to 85% for a conclusion with less
evidence behind it.

The operator's framing was right — FJ13 did reach 7 of 8 stations silent, and
that callsign appears in all 37 stored snapshots. The reader could not know,
because the bundle was a single frame. A file that cannot answer the first
question anyone asks invites the reader to answer it themselves.

**Fix:** `cell_history` — snapshot counts, the peak silent/baseline ever
reached, a recent series, and how often each callsign was named silent.
Confirmed working: the next external reader used it unprompted to spot two
gateways that were silent in 371 of 377 snapshots and discounted them.

### F-2026-08-12-06 — station "type" reads as fact when it is a symbol choice
**Source:** Gemini and DeepSeek both · **Verdict:** our fault
**Closed:** v3.2.7

`type: "rain-shower"` sent the first reading of a D-Star node toward "routine
automated weather station". The field is derived from the APRS symbol the
operator picked, not from the equipment.

**Fix:** stated in the caveats of both the silence and station bundles.

### F-2026-08-12-08 — a test that stubs the function under test proves nothing
**Source:** operator, propagation popup on the live map · **Verdict:** our fault
**Closed:** v3.2.9

"Copy as AI prompt" put nothing on the clipboard and showed no warning. The
endpoint was healthy — the same link returned 200 with a full bundle.

Chrome resolves `navigator.clipboard.write` even when the promise inside
`ClipboardItem` rejects. That resolution was being read as proof the copy had
happened, so a failed fetch produced *"Evidence copied"* with the clipboard
untouched — inviting a paste of whatever was there before. The same shape as
F-2026-08-12 v3.2.1: a failed copy passing as a successful one, arriving
through a different door.

The reason it survived a test pass is the part worth keeping. The v3.2.7 test
did this:

```js
window.propEvidence = function(c,g,t,p){ called = {...} };
links[1].click();
```

It stubbed the very function it was testing. It proved the button was wired to
*something* and nothing whatsoever about what the button does. Only the success
path was ever exercised end to end; the four failure branches had never run.

**Rule:** never stub the unit under test. Stub its boundaries — fetch, the
clipboard — and let the real code run. Enumerate the failure branches
explicitly: server error, network failure, permission refusal, synchronous
throw, success. All five are checked now, across the three exports that share
the exporter.

### F-2026-08-12-07 — a pip resolver error lists the constraints of versions it rejected
**Source:** building the 32-bit Windows release · **Verdict:** my own error, published
**Closed:** corrected in the v3.2.4 release notes, `requirements-build-win32.txt` and here

A pip backtracking log was read as the current dependency cap and written into
release notes as fact: that every `atproto` release requires
`cryptography<46`. It does not — 0.0.69 requires `>=41.0.7,<47`. The `<46` lines
came from *older* atproto versions pip was searching through because
cryptography 48 has no 32-bit Windows wheel.

**Rule:** check `importlib.metadata.requires()` or the PyPI `requires_dist` of
the *installed* version before quoting a constraint. A resolver error describes
the search, not the answer.

The published release notes carry a visible correction rather than a silent
edit, because quietly fixing it would hide that the wrong version was out
there.

---

## F-2026-08-18-01 — a ceiling meant for the bill was silencing the free answers

The AI gateway's `daily_limit` sat in front of every reply. Its own docstring
says why it exists: "one viral post away from a bill they did not agree to."

Once the registry lookups landed, that placement was wrong in both directions.
Every template answer — a position from memory, a weather reading already
ingested — spent a unit of somebody's API budget while making no API call at
all. And once the ceiling was reached the gateway refused to tell its own
sender where its own sender was, which it can do offline, for free, from data
already in RAM.

**Verdict: file's fault, and mine.** Nothing reasoned badly. The check was
written when every answer cost money, that stopped being true, and it was not
moved. The class is worth naming: *a guard placed correctly for one code path
does not follow that path when a cheaper one is added beside it.* The same
question applies to the rate limiter and it comes out the other way — that one
is about RF airtime, which a template answer costs exactly as much as a model
answer does. Rate limit stays in front; the ceiling now guards `_ask_ai` alone.

`tools/check_weather.py` asserts an exhausted quota still answers.

---

## F-2026-08-18-02 — the radius was a guess, and the measurement inverted it

`wx_radius_km` shipped at 100 km. It sounded like the distance past which a
temperature stops describing where you are, and as a statement about weather
that is roughly true.

It is not a statement about weather. It is a statement about APRS weather
station density, which is a different thing entirely and varies by country.
Measured against the live registry afterwards: **235 stations within 100 km of
this instance's own operator, none of them measuring weather; nearest that did,
213 km.** At the shipped value this gateway would have refused every weather
question ever put to it, in the one region it was built for, and the logs would
have shown a working feature answering honestly.

**Verdict: file's fault.** No model was involved — this was a plausible
constant written without measuring the thing it constrains. It is the same
error as F-2026-08-16-01 one layer up: a number that looks like a physical
threshold but is actually a property of our own coverage.

The number is now the operator's. What makes a far reading safe to send is not
the ceiling but the disclosure — the reply names the distance and the age, so
a 213 km answer can be judged rather than believed.

---

## F-2026-08-21-01 — the gateway signed itself with the asker's callsign

First test after the badge deploy, on the live public service:

```
RX from TA3HRJ-10: Test
TX to TA3HRJ-10: Test received. 73 de TA3HRJ-10 gateway.
```

TA3HRJ-10 is the station that **asked**. The service took the sender's
callsign out of the packet header and signed itself with it, using DE, on the
air, days after the thing was announced publicly.

The system prompt forbids this in as many words, and has since the identity
work: *"You are not a station and have no callsign of your own. Never sign as
another callsign, never use DE with one, and do not role-play a QSO."*

**Verdict: model's fault, and therefore the file's problem anyway.** Nothing
was missing from the prompt — it named the exact construct the model then
produced. That is the whole finding: *a prohibition stated in prose is not a
constraint.* §G and §H had already reached this conclusion from the other
direction, by taking distance, age and position out of the model's hands and
into a template. This is the same rule applied to something the model must
**not** say rather than something it must say.

`_strip_signature()` now cuts the sign-off before the answer is split into
packets, and logs when it fires — which is also how the frequency finally
gets measured, since the journal could not answer that (F-2026-08-21-02).

Two edges the first version got wrong, both found by probing rather than
reasoning:

- an arbitrary `len(head) >= 15` threshold sent the live case down the wrong
  branch and produced *"Test received. gateway"*
- an answer that was **only** a sign-off excised to an empty string, hit an
  `or text` fallback, and was returned with the callsign fully intact — the
  single case where the entire transmission is a false identification

There is no length judgement to make. Either something precedes the sign-off,
or something follows it, or the answer was nothing but a sign-off and `73`
says the same thing while claiming no callsign.

`tools/check_signature.py` holds both directions: no sign-off reaches the
air, and Turkish "de"/"da" — one of the commonest words in the language — is
never mistaken for one.

---

## F-2026-08-21-02 — the packet feed ate the journal, and the evidence with it

Trying to measure how often the model signs with a false callsign
(F-2026-08-21-01), the answer came back: six responses, all recent. Widening
the window from 3 days to 14 returned the same six. The journal did not go
back further.

Asked the server rather than guessing again:

```
journal lines, last hour    : 319,051
of those, [logger]          : 310,328   (97.3%)
bytes, last hour            : ~47 MB
journalctl --disk-usage     : 4.0 G
oldest entry, WHOLE journal : 16 hours
last boot                   : two weeks earlier
```

`/var/log/journal` exists and `journald.conf` is entirely stock. **Nobody
configured a limit** — journald's default `SystemMaxUse` is min(10% of the
filesystem, 4 GB), the ring hit it, and in World Mode the packet feed refills
it faster than anything else can survive. Every operational line the agent
writes is evicted inside a day.

**Verdict: file's fault, and self-inflicted with a straight face.** The
mechanism is deliberate. `Extension._emit()` writes to the real stderr *as
well as* the Web GUI queue, and its comment says exactly why: so a
server-side operator could confirm from `journalctl` that an extension had
actually initialised. That fix is what makes `journalctl` useless for the
same purpose. Nothing reasoned badly — a decision that was right for
occasional status lines was applied to a firehose.

The class is worth naming, and it is the second time in one day: *a mechanism
sized for one call site behaves differently at another with 10,000× the
volume.* F-2026-08-18-01 was the same shape — a daily ceiling written when
every answer cost money, still counting once answers were free.

Fixed by separating volume from severity rather than by raising a limit.
`Extension.feed()` is a new channel for per-packet output: Live Log yes,
journald never, plus an optional rotating `log_file`, because the raw feed is
genuinely used for diagnosis and deleting it outright was the worse trade.
Startup, warnings and errors are untouched and still reach the journal —
that was the point of the original mechanism and it survives.

`tools/check_feedlog.py` defends the boundary in both directions, including
that an error still reaches journald and that an unwritable path degrades to
Live-Log-only instead of stopping the agent.

**Decided: left alone.** The 4 GB already on disk is stale packet data. Disk
is not the issue — 4% of a filesystem at 33%. The measurable cost is query
time: immediately after the fix, *"what did the agent do in the last 24
hours"* took **114.6 s and returned 4,741,402 lines**, which is why a journal
grep timed out during the investigation itself. But every one of those lines
predates the fix, so time-filtered queries stop touching them within a day and
the problem expires on its own. Only unfiltered queries, or ones reaching back
past 2026-08-21, stay slow. Vacuuming would buy one day of patience at the
cost of the only diagnostic history there is.

Going the other way: at 41 lines/minute the same 4 GB ring now holds **months**
of diagnostics, which is what this finding was about.

---

## F-2026-08-22-01 — a gate can be "established" and still be judged by the floor

Found by building the test for F-2026-08-16-01, not by a reading. Reconstructing
the STN034 case offline printed this:

```
samples 40, ema 0.1 km, gate_bar 0.3 km, threshold 300.0 km
judged_by: "gate baseline"
```

The gate has 40 samples, so it is established. Its own bar is
`max(3 × 0.1, 0.1 + 4 × 0.0)` = **0.3 km** — below the 300 km floor. So the
floor is what actually stopped everything shorter; the gate's history decided
nothing. The link was nevertheless labelled *"judged against this gate's own
history"*, drawn with the heavy line reserved for the strong claim, and its
`established: true` fed the bundle's confident wording.

**The label was wrong exactly on the links this finding set out to study.**
Every case in F-2026-08-16-01 is a low-EMA gate; that is what produced the
four-digit multiplier in the first place. So the field that was supposed to
tell a reader how much to trust the flag was at its least trustworthy where it
mattered most.

`samples` answers *does this gate have a history*. It was being read as
*did that history decide anything*, and on a low-EMA gate those are different
questions.

| change | state |
|---|---|
| `judged_by` gets a third state: gate baseline / floor, gate's own bar is lower / floor alone | ✅ v3.2.81 |
| the popup and the line weight follow `judged_by`, not `established` | ✅ v3.2.81 |
| the bundle's `reading` splits into the same three cases — the "would it still be flagged if established" counterfactual belongs to young gates only, and on an established low-EMA gate it printed *"3x that figure, which here would be 0 km, so this link clears that bar"*, which reads as corroboration and is arithmetic on a near-zero number | ✅ v3.2.81 |
| **the opening alert at `web_gui.py` filters on `established`** — by the same reasoning these links were flagged by the floor alone and should not raise a notification either | **OPEN** |

The open row is deliberately not in v3.2.81. It changes what puts a
notification on somebody's phone, which is a detection change and needs its own
evidence — how many current openings are built out of these links — not a
same-day guess made while fixing something else.

**Nobody's fault but the code's**, and no model was involved. The value here is
the method: the finding fell out of writing a test that reconstructs the exact
case from the log, which is cheaper than another export round.

---

## F-2026-08-22-02 — the check would have passed by examining nothing

`tools/check_prop_bundle.py` reads the live ring buffer. The ring is in memory.
The deploy that ships a fix **restarts the service**, so the command used to
prove the fix ran against an empty buffer:

```
no anomalous links right now — nothing to check
EXIT=0
```

A clean exit from an examination that never happened. Caught by predicting it
rather than by seeing it, half an hour before the deploy — and it is the same
defect as the one the whole package is about: a number that looks like a
verdict and is an artefact of how it was produced.

Fixed before deploying: an empty buffer, or a run where no link's evidence
could be fetched, now exits 1 and says why. Confirmed live — the first run
after the v3.2.81 deploy printed exactly that failure.

A second artefact of the same kind, not a defect but worth writing down: the
red this package worked from was **"43 problems across 12 links"**, and that
figure is stable because `--max 12` caps the sample, not because the same links
persist. The pool was 33 on 2026-08-21 and 93 on the 22nd. Read the cap, not
the constancy.

---

## F-2026-08-22-03 — the check was holding one link's decision against another link's baseline

Surfaced by fixing F-2026-08-16-01. With the baseline now recorded per link,
the check still reported drift on three of twelve — 3357 samples against 3258.
It was not drift.

`/api/prop/evidence` matches on `call` + `gate`, and takes the most RECENT
record when no `ts` is given. The check never sent one. **Sender→gate pairs
repeat**, because the same station beacons from the same spot and is flagged
again each time:

```
STN055-15    -> STN056-1    19 records
STN057-1   -> STN058-15    7 records, all at an identical 373.9 km
STN059-3   -> STN060-3     3
```

So link A's `at_flag` was being compared with link B's `gate_baseline`, and the
difference was read as the event contaminating its own history. **The defect
was invisible for as long as the bug it was hunting existed**: while
`gate_baseline` was read live it was larger than `at_flag` either way, so the
assertion fired for the right reason by accident.

Fixed: the check sends `ts`, and refuses to run any assertion if the bundle
answers with a different timestamp than the one asked for — a mismatch is now
its own named failure rather than a wrong number. Negative control run: with
the `ts` removed and that guard kept, it reports exactly the three pairs above
and exits 1.

**Two things fall out of this that are not about the check.**

The repeat counts are measured evidence for F-2026-08-12-09's open item — the
repeat count for a sender→gate pair. Nineteen records of one pair at one
distance is not nineteen findings, and the map draws the same line nineteen
times.

`STN057-1 → STN058-15` is a calibration case for F-2026-08-12-03: 373.9 km
against a gate whose own bar sits at 300–366 km, flagged, which lifts the bar,
which it then clears again. A gate oscillating around its own threshold.

---

## F-2026-08-24-01 — 4646 km measured to a point that does not exist

An evidence bundle for STN061-12 -> STN062, exported at v3.2.83, reported an
anomalous RF link of 4646.2 km. **Every part of the bundle's own machinery was
sound.** Package B's head had landed and it showed: `at_flag` carried `sigma_km`
and `threshold_km`, `gate_baseline` was flag-time and said so, its sample count
equalled `at_flag`'s rather than exceeding it, `gate_baseline_now` sat in its
own block, and the multiplier divided by the threshold rather than the EMA. The
threshold arithmetic reproduces to the decimal:

```
max(3 x 317.8, 317.8 + 4 x 1019.6) = max(953.4, 4396.2) = 4396.2
4646.2 / 4396.2 = 1.057   ->  published as 1.1x
```

The sender's reported position was **lat 93.093, lon 986.8757**.

Latitude stops at 90 and longitude at 180. This is not a position that is
wrong; it is not a position. Reproduced from the parser in one line each:

```
_ddmm_to_decimal("93",  "05.58", "N")  -> 93.093
_ddmm_to_decimal("986", "52.54", "E")  -> 986.87567
```

APRS sends positions as `DDMM.mm` / `DDDMM.mm`. `_RE_POS_UNCOMP` matches the
digit *shape* and nothing ever asks whether the degrees are in range, so a
corrupt packet decoded cleanly and the locator, the haversine, the gate's
distance baseline and the map all worked on it.

**Verdict: file's fault, twice over.**

**First**, `detection.excluded` claims to drop "GPS garbage" — but only by an
upper distance bound. This link measured 4646 km against a 5000 km ceiling, so
nothing tested it. It was excluded by luck, and luck ran out. *Range is not
validity*, and the test belongs where the number is born rather than four
layers downstream.

**Second, and worse: the bundle offered a false ambiguity about it.**
`position_corroboration` reported

> "either the position is wrong, or the operator is transmitting away from
> home, and this evidence cannot separate those"

That sentence is correct in general and wrong here. An operator away from home
is still on Earth. The check ran a callsign-prefix comparison against a
coordinate it should have refused to accept, and then described the result in
the careful, balanced language reserved for genuinely ambiguous cases. A reader
handed that would weigh two possibilities where there is only one. This is the
same defect class as F-2026-08-16-01: not a missing fact, but a confident
statement built on an input nobody validated.

Fixed at the parser. `_on_earth()` gates both the uncompressed and the
compressed path; an out-of-range position sets `position_invalid` and the
lat/lon/locator fields are simply absent. The rest of the packet is kept — the
symbol, the comment and any weather in it were never in doubt, and a station
with no position is something the registry already handles.

`tools/check_coords.py` holds the live failure, both boundaries (90 and 180 are
real places, 90.001 is not), the compressed path, and — the direction this
fails if someone tightens it too far — that an ordinary position is untouched.
`tools/check_prop_bundle.py` gains a fifth assertion: no published link may
have an endpoint off the Earth.

**SQLite was a second front door.** Fixing the parser stops new impossible
positions arriving and does nothing about the ones already written: the live
database held **47 stations** whose coordinates are not on Earth, reloaded on
every start. Their stored locators show what they went through on the way in —
`3M-84Od`, `[O91qm`, `jK44rc`, `AR-85Pw` — strings `_latlon_to_locator`
produced from out-of-range input, which no Maidenhead grid can contain. A
validity rule enforced at one entrance is not enforced. `load_sqlite()` now
applies the same test, imported from the parser rather than copied, drops the
position while keeping the station, and reports the count through `web_gui`
instead of teaching a pure library to print.

**And the first version of that report was itself false**, which is worth
recording rather than quietly correcting. Shipped as v3.2.85, the live load
announced:

```
[station-db] dropped 28086 stored position(s) that were not on Earth
```

A direct query of the same database counts **47**. The other ~28,000 are
stations that never carried a position at all: the branch treated *absent* and
*impossible* as one case and then asserted the second about both. It also
blanked `locator` for every one of them, and a locator can arrive from the
repeater database with no lat/lon ever parsed — so it did discard something,
just not the thing it named.

There are three cases, not two. A number stated to an operator with confidence,
produced by counting the wrong set, is the same defect as the one this whole
finding is about — made while fixing it, and caught only because the live
figure disagreed with a query run ten minutes earlier. `check_coords.py` now
holds the distinction: a position-less row must not be counted, and must keep
its locator.

**Still open — the poisoned baseline.** STN062's own figures show the damage
already done: mean 317.8 km and sigma 1019.6 km at flag time, and nine samples
later mean 1518.6 km, sigma 2167.5 km. For an EMA at alpha = 0.05 to move that
far in nine steps, the arriving samples must average about **3565 km** — so
this was not one bad packet but a stream. The parser fix stops new ones; it
does not un-teach a gate that has already learned garbage as its normal, and a
gate whose sigma is 3.2x its mean will not flag the next real opening. Whether
affected baselines should be reset, and how such a gate is identified, is a
question for §D rather than something to decide here.

---

## F-2026-08-25-01 — the check was taught to ask; the server was never taught to answer

Sibling of F-2026-08-22-03, and the half of it that did not ship.

That finding established that `/api/prop/evidence` answers with the most recent
record for a `call`+`gate` pair, and fixed it by teaching **the check** to send
a `ts` and refuse every assertion if the bundle answered with a different one.
The server side was never touched. It still matched on
`abs(l["ts"] - want_ts) <= 300` while walking the ring **newest-first**, so for
any pair beaconing faster than five minutes it could not return the record it
was asked for — it returned the newest one inside the tolerance.

**How it surfaced.** `check_prop_bundle.py --max 12` exited 0 on 2026-08-22 and
1 on 2026-08-25 with no detector code changing in between. Nothing had
regressed; see F-2026-08-25-02 for why the sample decided it.

Measured on the live feed, 2026-08-25:

```
STN063-9 -> STN064-10: asked for ts 1787652150, answered 1787652439  (+289 s)
STN063-9 -> STN064-10: asked for ts 1787652166, answered 1787652439  (+273 s)
STN063-9 -> STN064-10: asked for ts 1787652181, answered 1787652439  (+258 s)
```

Six consecutive requests, one answer. That pair beacons about every 15 s, which
puts roughly twenty records inside a 300 s window; the newest wins every time.

**Verdict: file's fault.** The consequence is exactly the one §B exists to
remove — the reader is handed one link's `at_flag` beside another link's
`gate_baseline` and cannot see that they belong to different events. F-16 and
F-2026-08-16-01 closed that circle at the recording end. This is the same
circle re-entering through the retrieval end.

**Fixed in v3.2.87.** Exact `ts` wins outright. The tolerance stays, because a
`ts` taken from a stored event is rounded to the event rather than the link and
that is a fair thing to want — but it now resolves to the **nearest** record,
never the newest. Nearest is what the tolerance always meant; newest is what
made it wrong.

**The stored-event path was a second door**, and got the same rule. Its window
is ±3600 s, twelve times the ring's tolerance, so a repeated pair is *likelier*
there, not less; it had been taking the first match in the list. A validity
rule enforced at one entrance is not enforced — the third time this project has
written that sentence (F-2026-08-24-01, the daily quota, and now this).

`tools/check_prop_ts.py` is new and holds it offline: it builds the burst
itself, twenty records at 15 s spanning 285 s against the 300 s tolerance, and
drives the real handler. Proven in both directions before it was trusted — 0
problems against the fix, **39 against the pre-fix ring logic** (nineteen of
twenty records plus the nearest-versus-newest case), and 1 against the pre-fix
stored-event path from assertion 5 alone. A check that has only been seen to
pass has not been seen to work.

---

## F-2026-08-25-02 — a check whose sample is chosen by luck reports the weather, not the code

F-2026-08-22-02 recorded that `check_prop_bundle` would have passed by
examining nothing, and made an empty ring a failure. This is the same defect
one level in: the run was not empty, it was **unrepresentative**, and that was
enough.

The `ts` assertion can only fire when a sender→gate pair repeats inside the
endpoint's 300 s tolerance. `--max` takes the first N links. On 2026-08-22 the
top twelve held no such pair, so the check reported 0 problems over a fault
that was live at the time and had been since v3.2.81.

Measured side by side on 2026-08-25 — same process, same minute, one via the
admin API on the VPS and one via the public view:

| sampling | result |
|---|---|
| first `--max` links | **0 problems, exit 0** |
| repeat-pairs first | **6 problems, exit 1** |

**Verdict: our fault, and the more expensive kind** — a green that is wrong
costs more than a red that is noisy, because it closes the question. HANDOFF
listed this check as verification still owed; run in its old form that morning
it would have been ticked off.

**Fixed in v3.2.87.** Links whose pair repeats inside the tolerance are sampled
first, and the run prints how many of the sample came from them. A window that
genuinely contains none is now visible as such rather than passing silently.
They are also where a wrong baseline does the most damage: a pair flagged
nineteen times is nineteen chances to publish another event's history.

**Left undecided, deliberately.** The check still exits 0 when the sample
contains no repeating pair — the condition is reported, not fatal. Making it
fatal is the complete fix and would turn the hour after every deploy red, which
trains a reader to ignore the colour. That trade is the operator's to make, not
a thing to settle inside a fix for something else. The first live run after the
v3.2.87 deploy printed exactly this state:

```
sample: 1 of 1 links, 0 of them from pairs that repeat inside the 300 s tolerance
0 problems
```

Correct, honest, and worth nothing as a verification — which is now legible
from the output alone.

---

## F-2026-08-25-03 — a gate in the open Atlantic, and it passes every test we have

F-2026-08-24-01 taught the parser that latitude stops at 90 and longitude at
180, and gave `check_prop_bundle` a fifth assertion: no published link may have
an endpoint off the Earth. Run across all 400 endpoints of a 200-link sample on
2026-08-25, that assertion **passes**.

The worst link in the same sample:

```
STN063-9  38.4232 N,  22.4882 E   (Greece)
STN064-10 55.2734 N, -41.0935 W   (open North Atlantic)
                                   4984.0 km, 17 records in a 7.4 h window
```

55 N, 41 W is about 500 km south of Greenland's southern tip. There is no land
there. Both callsigns are `SV` — Greece — and Greece is roughly 1,000 km
across.

**It clears every guard this project has built.** The position is on the Earth,
so assertion 5 passes. The link is 4984 km against the 5000 km GPS-garbage
ceiling, so `detection.excluded` lets it through — by 16 km, which is the same
kind of luck F-2026-08-24-01 said had run out. `check_prop_bundle` reports 0
problems on it.

**Verdict: file's fault, and a gap rather than a bug.** *Range is not validity*
was the lesson of the 24th; this adds *and neither is being on the planet*. The
one independent fact available about a self-reported coordinate — the area its
callsign prefix is allocated to — is already computed by
`_prop_position_corroboration`, but only for the **sender**. Baselines are kept
per gate, gates are what the propagation detector reasons about, and a gate's
position is unchecked.

This is F-23's live example, arriving before F-23 was written. A gate producing
17 of 200 records in one window is precisely the "anomalous fraction" that
finding proposes to carry, and it reads today as 17 separate discoveries. It is
also why NEXT.md's rule that **F-22 must not ship without F-23** is right: group
openings by receiving gate while this gate is trusted and it will manufacture
apparent openings out of everything it hears.

Not fixed. Recorded so that the next reading of a long link starts by asking
where the gate claims to be.

### Correction, 2026-08-26 — two of the three claims above are wrong

Written from inference rather than from the function, and the function says
otherwise. Kept per the rule at the top of this file.

**Wrong: "`_prop_position_corroboration` runs on the sender only."** It checks
both ends and always has:

```python
gate = station_db_module.position_corroboration(
    link.get("gate"), link.get("g_lat"), link.get("g_lon"))
```

Run against the gate in question it returns exactly what it should:

```
STN064-10 -> consistent: False, region: Greece,
             'position falls OUTSIDE the area this prefix is allocated to'
```

So the bundle was not silent about this gate. The verdict would have been
`contradicted`, and per F-2026-08-15-46 a contradicted link is already dropped
before the opening grouping — which also makes the claim that this gate
"blocks F-22" weaker than stated. It cannot manufacture an opening.

**Wrong, and this is the useful correction: the gap is not that gates are
unchecked, it is *where* the check sits.** `position_corroboration` runs at
export time and at the grouping stage. The detector in `station_db._prop_check`
never consults it, and the per-gate baseline is updated **before any validity
test at all** — the EMA write is the first thing in the block, above even
`if dist < PROP_MIN_KM: return`. The only positional sanity the detector
applies to a gate is a Null Island test, which 55 N 41 W passes.

So every link measured to a phantom gate position teaches that gate's distance
baseline. The comment beside the update states the intent plainly:

> "The link still updates the baseline afterwards, so a permanently
> misconfigured 'DX' station gradually becomes that gate's normal and stops
> alerting."

That is deliberate self-healing for a misconfigured **sender**. For a
misconfigured **gate** it inverts: every link through it is inflated, the
baseline climbs, and real openings at that gate become undetectable. Same
failure as the poisoned STN062 baseline in the open question at the end of
F-2026-08-24-01, arriving through the gate's own position rather than its
senders'.

**And the prefix test is the wrong instrument for gates anyway.** Measured over
a fresh 174-link pool, 90 distinct gates:

| test | gates caught |
|---|---|
| position contradicts own callsign prefix | **2** |
| every link through the gate flagged, AND baseline under 20 samples | **7** |

Both prefix hits are almost certainly legitimate: `STN065-10` and `STN066-2`,
Swedish callsigns reporting from 38.2 N, 0.5 W — Alicante. Swedish operators
wintering on the Costa Blanca is the single most ordinary explanation there is,
and it is the exact ambiguity the corroboration note already describes. A test
with a 2.3% hit rate whose every hit is a false positive is not a test.

What separates STN064-10 is not that its prefix disagrees — it is that the
position is in the open ocean, and "is this on land" needs a landmask this
project has no reason to carry.

**F-23's own instrument does the job without any geography.** The anomalous
fraction alone is not enough — it catches genuine consecutive openings at
mature gates (`STN067-10` at samples 5979–5980, `STN068-8` at 1739–1740, both
2 of 2). Paired with a young baseline it isolates the shape:

```
STN069-7     14 flags of 14 links   samples  6-19   max  333 km
STN070-1    10 flags of 10 links   samples 10-19   max 2044 km
STN071        8 flags of  8 links   samples  0- 7   max  388 km
STN072-14    5 flags of  5 links   samples  4- 8   max  447 km
```

`STN069-7` is the clearest: fourteen consecutive links, every one flagged, none
further than 333 km. A gate that hears nothing closer than the floor is either
somewhere very strange or not where it says it is.

**Still a candidate signal, not a verdict.** A genuinely new gate somewhere
remote would look identical, and 51 of the 90 gates in this pool contributed a
single flag each, so the population is thin. This gives F-23 a starting
threshold and a measured base rate; it does not give it a rule.

---

## F-2026-08-25-04 — F-03's split has flipped, and the README still carries the old one

F-2026-08-15-46 answered F-03 on 200 live anomalous links:

| | 2026-08-15 | 2026-08-25 |
|---|---|---|
| flagged by the gate's **own** threshold | 48 (24%) | **152 (76%)** |
| flagged by the **300 km floor alone** | 152 (76%) | **48 (24%)** |

Same sample size, same endpoint, ten days apart. Gate baselines have been
persisting since v3.2.34; on 2026-08-15 only 53.9% of gates had crossed the 20
samples their own threshold needs. More of them have now, and the split moved
with it. The two figures being an exact swap is arithmetic — both samples are
200 — not a second finding.

Today's 200 break down further:

| what decided the flag | links |
|---|---|
| the gate's own baseline | 79 |
| the 300 km floor, gate established but its own bar lower | 73 |
| the 300 km floor alone, gate not established | 48 |

**The floor is not manufacturing those 73.** Their gates' own bars run to a
median of 177 km and a maximum of 293 km — all below 300 — so every one of
those links, being ≥300 km by definition, would have cleared the gate's own
standard too. There the floor is the *stricter* test.

**The 48 are repetition, not discovery.** They come from 12 distinct gates, and
17 of them are the single pair in F-2026-08-25-03.

**What this does NOT re-measure, and an earlier draft of this entry got wrong.**
F-2026-08-15-46's other figure — that 87% of young-gate flags would not clear 3×
if their gate were established — is untouched here. That counterfactual needs
the gate's would-be bar, and `at_flag.gate_bar_km` is `null` for exactly the
population it applies to. So the noise rate within young gates stands as last
measured; only the split between the two branches has moved. Claiming otherwise
would be the F-16 denominator mistake in a new coat: answering a question with
a number that cannot address it.

**Product consequence, not yet acted on.** The README states *"76% of flags
come from the floor alone and 87% of those would not have been flagged had
their gate been established."* The first clause is now the wrong way round. The
second is still the best available reading. Per house rule the correction is a
draft first — it is public text, and a number that moves with gate maturity
should probably not be quoted as a constant at all.

---

## F-2026-08-26-01 — the poisoned baseline heals itself, unless the gate is the thing that is wrong

Answers the open question left at the end of F-2026-08-24-01, and hands F-23
an instrument that needs no window at all.

The question was whether a gate whose baseline has learned garbage should be
reset, and how such a gate would be identified. Both halves turn out to be
answerable from `meta.prop_gate_stats`, which persists `[samples, mean, var]`
for every gate — **8,422 of them, 7,316 established**. No polling, no waiting
for the ring to refill.

### STN062 recovered on its own

The question recorded it at mean 1518.6 km, sigma 2167.5 km, nine samples after
the flag, and asked whether that gate would ever flag a real opening again.
Measured 2026-08-26:

```
STN062   samples=1935   mean=96.8 km   sigma=37.1 km   own bar=290.5 km
```

Below the 300 km floor. The EMA at alpha = 0.05 washed it out over roughly
1,900 samples once the parser stopped feeding it impossible positions. **No
reset was needed and none should be written.** The worry was real and
self-limiting.

### But it does not heal when the gate's own position is the fault

`STN064-10`, the gate from F-2026-08-25-03, sitting at 55.27 N / 41.09 W:

```
STN064-10   samples=77   mean=4979.4 km   sigma=4.7 km   own bar=14938.1 km
```

Its mean is 16 km under the 5000 km ceiling and its sigma is **4.7 km**. Every
link it measures returns almost exactly the same wrong distance, because the
error is not in the traffic — it is in the fixed coordinate everything is
measured *to*. An EMA cannot decay an error its input keeps re-supplying.

**That is the distinction the open question was missing.** A baseline poisoned
by transient bad senders recovers. A baseline poisoned by the gate's own
position never does, because the poison is systematic.

### The consequence has a name: the gate goes permanently deaf

A gate's bar is `max(3·mean, mean + 4·sigma)`. Once that exceeds the 5000 km
ceiling, no link can ever clear it — anything longer is discarded as GPS
garbage *before* the comparison. The gate stops flagging, silently, forever.

**25 of 7,316 established gates (0.34%) are already there.** Two of them were
watched crossing over inside one 7.4 h window:

| gate | in the anomaly pool | now | |
|---|---|---|---|
| `STN070-1` | 10 flags of 10 links, samples 10–19 | samples 23, bar 5778 km | **deaf** |
| `STN069-7` | 14 flags of 14 links, samples 6–19 | samples 21, bar 1001 km | silent — it hears nothing past 334 km |

Both flagged *everything* while young, because the floor decided; the moment
they crossed 20 samples their own bar was already above anything they would
ever hear. There is no state in between. A gate goes from flagging every link
to flagging none, and nothing reports it.

### The instrument: a high mean with almost no spread

A gate in the wrong place measures the *same* wrong distance every time. Real
DX has spread. Of the 45 established gates with a mean at or above 1,000 km,
**13 have a sigma under 10% of that mean** and 32 have honest variance:

```
STN073      n=514   mean=1694.9   sigma=  0.0   cv=0.000
STN074-2    n=793   mean=1250.5   sigma=  0.4   cv=0.000
STN075-12   n=111   mean=1390.2   sigma=  0.0   cv=0.000
STN064-10   n= 77   mean=4979.4   sigma=  4.7   cv=0.001
STN076-10   n= 96   mean=3162.7   sigma=  2.6   cv=0.001
STN077       n= 32   mean=3104.3   sigma=  2.9   cv=0.001
```

against, for contrast:

```
STN031-8    n=299   mean=2019.6   sigma=1012.7  cv=0.50
STN078-7     n= 35   mean=2286.8   sigma= 824.3  cv=0.36
```

`STN074-2` is the one to read twice: **793 links, all at 1250.5 km ± 0.4 km.**
No propagation mechanism produces that. Neither does a busy gate. It is one
fixed geometry, repeated, and 1250 km is far past terrestrial VHF — so one of
the two positions in it is wrong.

**The rule identifies a broken pair, not a guilty end.** `mean ≥ 1000 km AND
sigma < 0.1·mean` says the baseline is built from a fixed impossible distance;
it does not say whether the gate or its single correspondent is misplaced. For
the purpose it is needed for — deciding whether this gate's baseline can be
trusted — that is enough, and claiming more would repeat the mistake corrected
in F-2026-08-25-03.

### Why this replaces the plan to widen the window

The correction to F-2026-08-25-03 proposed collecting anomalies over days to
see whether "7 suspicious gates of 90" was real or sampling noise. It is not
needed. `prop_gate_stats` already holds every gate's lifetime count and spread,
so the population is 7,316 rather than 90 and the measurement is immediate.
`prop_history` cannot substitute for it either — checked, and it stores only
**opening events**: 271 rows over 14.0 days carrying 666 links, roughly 8% of
anomalies, and biased against exactly these cases since a contradicted link is
dropped before grouping.

**A cross-check that fell out of the same read.** 6,537 of 7,316 established
gates (89.4%) have an own bar *below* the 300 km floor. That is the same shape
F-2026-08-25-04 measured from the live pool, from an independent direction and
a population 36× larger.

**Not fixed, and one decision is not ours.** Nothing here changes detection.
What it supports: reporting a deaf gate rather than letting it go quiet
unnoticed, and refusing to build an opening on a gate whose baseline matches
the fixed-distance signature. Whether a deaf gate's baseline should be reset —
now knowing that only the systematically-poisoned ones stay broken — is the
§D question, and it now has 25 named cases to be decided against instead of a
hypothetical.

---

## F-2026-08-26-02 — do not reset a deaf gate: the deafness is the quarantine

Answers the §D question left open by F-2026-08-26-01 — reset a deaf gate's
baseline, or only report it? **Report only.** The reporting shipped in v3.2.88;
nothing further should be built, and this entry exists to stop it being built
later by someone who reads "25 gates can no longer flag" as a bug report.

### What a reset would actually do

A reset makes the gate young again: under `PROP_MIN_SAMPLES` its own bar is
never consulted and the 300 km floor decides alone. So the question is simply
whether its typical link clears 300 km.

**All 25 of 25 do.** Median 6.8× the floor, lowest 1.4× (`STN079`), highest
16.6× (`STN064-10`). Every one of them would go from flagging *nothing* to
flagging essentially *everything it carries*.

`STN064-10` is the case that makes it concrete. It sits in the open Atlantic
and every link it measures returns ~4984 km to that phantom position. Reset it
and all of them are anomalies again — the 17-records-in-one-window flood that
started this whole thread. **The reset does not repair the gate; it inverts the
failure from silent-and-wrong to noisy-and-wrong, and noisy is worse**, because
noisy reaches the map and the notification channel.

### These are not gates whose trust should be restored

Distribution of mean reach across 7,317 established gates — what an igate
normally hears:

| | km |
|---|---|
| p10 | 3.1 |
| p25 | 8.2 |
| **p50** | **20.6** |
| p75 | 46.3 |
| p90 | 84.1 |
| p99 | 425.1 |
| p99.9 | 2640.1 |

**Every deaf gate sits at p98.96 or above**, 18 of them past p99.7. A gate
whose *normal* is 1,926 km is not measuring terrestrial VHF; the median gate
hears 20.6 km, two orders of magnitude away. Only 96 of 7,317 gates (1.31%)
have a mean reach past the 300 km floor at all, and 45 (0.62%) past 1,000 km.

**Of those 45, 22 are already deaf.** So roughly half the population of
implausibly far-reaching gates has already been taken out of service — by its
own baseline, silently, with nobody deciding it.

### That is the actual finding

The deafness is not the disease. It is an **accidental quarantine**, and on
this evidence it is quarantining close to the right set. Resetting would
release exactly the population that should not be released.

What is wrong with it is not the outcome but the mechanism: it is accidental,
undocumented until v3.2.88, and it arrives late — a gate must reach 20 samples
before its own bar is consulted, and until then the floor makes it flag
*everything*. `STN070-1` flagged 10 of the 10 links it carried, then went
permanently silent on the sample that made it established. Both halves of that
are wrong for the same reason, and a reset fixes neither.

**The principled version of what deafness does by accident is to exclude a gate
whose baseline shows the fixed-distance signature, explicitly and from the
start.** That is the open decision from F-2026-08-26-01, it changes detection,
and it is where this effort belongs — not in a reset.

### And a reset is not reversible

`prop_gate_stats` is the persisted record of what every gate normally hears,
rebuilt over months. Resetting on a diagnosis that has been in existence for
one day would destroy real history for any gate the rule caught wrongly, with
nothing to restore it from. The two writes are not symmetric: reporting can be
withdrawn, a reset cannot.

**Counter-evidence considered.** STN062, the gate that prompted the original
worry, healed unaided over ~1,900 samples once the parser stopped feeding it
impossible positions (F-2026-08-26-01). That is the genuinely transient case,
and it argues the same way: where there is real traffic the EMA already does
what a reset would do, more slowly and without discarding anything.

Where there is *not* enough traffic to heal, the gate is by definition barely
carrying links — so what it can no longer flag is close to nothing.

---

## F-2026-08-26-03 — one fixed error, three times, is not two senders

The principled version of what gate deafness was doing by accident
(F-2026-08-26-02). Shipped in v3.2.89, and the first change in this thread that
alters detection.

### The shape

Some gates measure the same large distance every time, because the error is a
fixed coordinate rather than anything in the traffic:

```
STN074-2    793 links at 1250.5 km ± 0.4 km
STN073      514 links at 1694.9 km, sigma exactly 0.0
```

Against the population: the median established gate's mean reach is **20.6 km**
and p90 is 84.1 km. No propagation mechanism produces 793 identical
long-distance measurements, and no busy gate does either. It is one geometry,
repeated.

### Why repetition is the dangerous part

An opening is *two or more distinct senders in one Maidenhead field within 30
minutes*. A repeated link supplies its own second sender. Audited over 14 days
of stored events, **3 of 246 openings existed only because of one** — and one
of the three is unambiguous:

```
STN080-10 -> STN074-2  1250.3 km
STN080-10 -> STN074-2  1250.3 km
STN080-10 -> STN074-2  1250.3 km
STN081-15 -> STN082-10    864.4 km
```

The second sender was real. The first was one fixed error, three times. That
opening was announced: a notification, an AI assessment, a line on the map.

1.2% of openings, roughly one every five days on the world feed. Small, and
each one spends real credibility.

### The rule is on the link, not the gate

A gate with this signature that suddenly measures a **different** distance has
made a real observation — and on such a gate it is the *only* observation worth
having. So a link is excluded only when it sits on the gate's own repeated
value: `|km − mean| ≤ max(3σ, 1% of mean)`.

Measured against the same 14 days, the blunt whole-gate rule and this one
remove **the same 3 openings**. The narrower rule therefore costs nothing today
and cannot silence a real observation tomorrow, which is the only basis on
which the narrower one is worth the extra code.

The 1% floor exists because a sigma near zero is a *real value* here, not a
degenerate one — `STN073` genuinely reads 0.0 — and `3σ` alone would make the
band razor-thin. On a 1250 km baseline the floor is still ±12.5 km, far tighter
than any genuine change in path length.

### Excluded from the grouping, not from the record

The link stays on the map under its own class. This is the same treatment a
position-contradicting link has had since F-2026-08-15-46, for the same reason:
**remove it from the inference, not from the observation.** A reader who wants
to know why a region did not open should still be able to see everything that
was heard there.

`prop_detection_params` now names both exclusions, so a bundle reader is told
what the rule dropped rather than left to notice an absence.

### Verification

Replayed through the real code against the live database: 246 stored openings,
**3 no longer reported, 6 individual links excluded** — matching the
independent audit exactly.

`tools/check_fixed_geometry.py` holds six assertions, including both live
shapes, the band edges either side of 12.5 km, and the four directions this
fails if someone widens it: an ordinary gate (mean 20.6 km), a real DX gate
with honest spread (`cv` 0.50), a young gate whose mean is still moving, and
the 1000 km condition itself. Proven against two reverted variants before being
trusted — the blunt whole-gate rule (3 problems) and the missing zero-sigma
floor (1).

### What this does not claim

It identifies a broken **pair**, not a guilty end: the gate's position may be
wrong, or its single correspondent's may be. For the decision at hand — whether
this link can serve as evidence of an opening — that distinction does not
matter, and asserting more would repeat the mistake corrected in
F-2026-08-25-03.

It also does not fix the other half of the `STN070-1` problem. A gate still
flags *everything* while it is young, because the floor decides alone until 20
samples. This rule needs an established mean, so it cannot help there. That
half remains open.

---

## F-2026-08-26-04 — five identical readings answer a different question than twenty

The other half of `STN070-1`, and the noisy one. Shipped in v3.2.90.

F-2026-08-26-03 stopped a gate's repeated distance from supplying its own
second sender, but the test needed an established mean — 20 samples — and the
damage happens before that. Until a gate reaches 20 samples the 300 km floor
decides alone, so a misplaced young gate flags **everything it carries**:

```
STN070-1    10 flags of 10 links, samples 10-19
STN056-1    19 identical records at 1170.6 km ± 0.35
```

`STN056-1` is the one worth pausing on. F-2026-08-22-03 recorded that pair
repeating 19 times four days ago, as an observation about the evidence
endpoint. The mechanism was sitting in the gate's own baseline the whole time:
nineteen samples, all the same distance, sub-metre spread. The symptom was
logged before the cause was visible, which is the ordinary way round and worth
noticing when it happens.

### Why the sample bar can be lower here

`PROP_MIN_SAMPLES = 20` exists to trust a **level** — how far this gate
normally hears. This test asks about **spread** — does the distance repeat —
and that converges far faster. Five identical readings settle it; twenty are
needed only for the mean.

So `PROP_GEOMETRY_MIN_SAMPLES = 5`, separate from `PROP_MIN_SAMPLES` and used
by nothing else.

### The threshold was measured, not chosen

Across 1,106 young gates on the live feed:

| bar | young gates caught |
|---|---|
| 3 | 8 |
| **5** | **6 (0.54%)** |
| 10 | 3 |

The six at 5 are unambiguous — every one under `cv` 0.006, two with a sigma of
exactly zero:

```
STN083-2    n=19  mean=3839.5  sigma=5.78  cv=0.0015
STN084-4     n= 8  mean=1717.0  sigma=9.85  cv=0.0057
STN085     n= 8  mean=1176.3  sigma=0.00  cv=0.0000
STN056-1   n=19  mean=1170.6  sigma=0.35  cv=0.0003
STN086-15   n=13  mean=1018.3  sigma=0.00  cv=0.0000
STN087-7   n= 6  mean=1009.0  sigma=0.30  cv=0.0003
```

And the boundary holds. The nearest young gate *not* caught is `STN088-7` at
`cv` 0.10, and `STN058-11` — mean 3838.9 km, sigma 531.9 — is correctly left
alone despite a mean higher than four of the six. **Spread is what separates a
gate that is somewhere strange from a gate that is not where it says it is**,
and it does that job at eight samples as well as at eight hundred.

Lowering the bar to 3 adds two gates on evidence too thin to call a repetition
— one station beaconing three times from one spot. Raising it to 10 loses
three genuinely fixed gates carrying 6 to 8 samples.

### What it does not buy, stated plainly

Replayed against the live database, the lower bar removes **no additional
stored openings** — still 3 of 246, the same 6 links. The six young gates it
catches did not appear in the last 14 days of events.

So its value is prospective: the repetition it stops joining future groupings,
and the marking below. That is what the evidence supports, and inflating it
into an opening count would be the same move F-2026-08-25-04 had to correct.

**A measurement still owed.** How much of the live anomaly list carries the
mark could not be taken — the ring held 6 links fifteen minutes after the
deploy, and reporting 0% from that would be the F-2026-08-25-02 trap with the
paint still wet. Worth taking once the ring has refilled.

### The link is marked, not removed

`at_flag` now carries `fixed_geometry`. The map was drawing nineteen identical
lines as nineteen discoveries; now it can say what they are. The link itself
stays — remove it from the inference, not from the record, which is the third
time this thread has landed on the same principle.

It is evaluated against the baseline *including* the link being judged, rather
than the flag-time convention the fields beside it follow. Deliberate: the
grouping pass reads the same live state a moment later, and the mark agreeing
with the decision matters more here than matching a convention.

---

## F-2026-08-26-05 — the fix for a false absence contained one, and the first live bundle showed it

F-09 shipped in v3.2.91: `opening: null` became four named states, so a reader
could tell "nothing was heard here" from "the rule is met and nothing was
written" from "this process cannot answer".

The fourth state, `unknown`, guarded the restart case — the counts come from
an in-memory ring a restart empties, so a fresh process must not report an
absence it cannot know. It fired when the buffer held **zero** links.

**The first live bundle fetched after the deploy, ten minutes later:**

```
opening_status.state : single_sender
buffer               : 1 links, window 1800 s
in_field             : anomalous_links 1, distinct_senders ['STN089']
```

One link in the ring — the link being asked about. `single_sender` reads as
"no second distinct sender appears in this field", which is true and worthless:
there was no second observation to be absent.

**The case that actually occurs is one, not zero**, because a bundle is
normally fetched for a link that is itself in the ring. So the false absence
this finding exists to remove came back at the boundary, inside its own fix.

Corrected in v3.2.92 to `<= 1`. Deliberately not a tuned threshold — it is
*the buffer contains nothing besides the link in question*, the point at which
the process has made no other observation at all. Verified live in the same
scenario: the state now reads `unknown` with the reason beside it.

**What this is worth recording for.** The defect was invisible offline. Every
planted fixture in `check_opening_state` had either a populated buffer or an
empty one, because those are the cases a person thinks of; the real world
served the third within ten minutes. Shipping it and looking at one live
bundle cost less than the test-writing that missed it would have. The check
now holds the case, so it cannot come back a third time.

---

## F-2026-08-26-06 — F-22 measured: grouping by gate would produce nothing, and the gap is a grid artefact

F-22 proposed grouping openings by receiving gate as well as by midpoint
field, on the reasoning that *the current rule cannot see the strongest
evidence there is — one gate hearing several distant unrelated senders*. It
was held back until a gate's trustworthiness could be measured, which arrived
in v3.2.88–90. Measured now. **Do not implement it.**

### The gap exists and is 1.1%

180 anomalous links over 7.74 hours, opening rule evaluated both ways inside
the same 30-minute window:

| | links | |
|---|---|---|
| both rules agree | 10 | 5.6% |
| field yes, gate no | 111 | 61.7% |
| **gate yes, field no** | **2** | **1.1%** |
| neither | 57 | 31.7% |

### And it produces no openings at all

Both gap links came from one gate, and both were flagged by the 300 km floor
alone:

```
STN090-1  -> STN091-1  435.9 km  field=FF  established=False  '300 km floor alone'
STN092-2  -> STN091-1  625.0 km  field=GF  established=False  '300 km floor alone'
```

`STN091-1` had 12 samples. The opening loop already drops links whose gate is
not established — the operator's decision, taken with F-43 attached, because
on a freshly restarted process every gate is young and an opening built from
those would be announcing the restart rather than the ionosphere.

So: **additional openings gate grouping would produce: 0.** The field rule
found 13 in the same ring.

**The two filters compose, and that is the whole answer.** Gate grouping only
diverges from field grouping when one gate's senders lie far apart in
different directions — which happens most at gates with few samples, scattered
distant traffic and no established baseline. Those are exactly the links the
established filter already removes. The case F-22 was designed to catch and
the case the detector already declines to trust are the same case.

### The gap is a grid artefact, not the geometry F-22 imagined

The two fields are `FF` and `GF` — **adjacent**. The midpoints did not land
1,600 km apart; they landed either side of a Maidenhead boundary. A field is
20° × 10°, roughly 1600 × 1100 km, and two links sharing a gate have midpoints
separated by half the distance between their senders. For those to fall in
different fields the senders must be ~2,000 km apart *or* the midpoints must
straddle a grid line. Here it was the second.

That reframes the residual: what the field rule occasionally loses is not
"one gate hearing several senders" but **an opening cut in half by a grid
line**. If that is ever worth fixing, the fix is neighbouring-field grouping,
not gate grouping — and it would be a different finding with its own
measurement.

### What stays

`context.at_this_gate` (v3.2.91) keeps reporting the gate grouping beside the
field one on every bundle. It costs nothing, it is what made this measurable
in one command instead of a hand analysis, and it lets the decision be
revisited on a different window without shipping anything.

**A caveat on the sample.** One 7.74-hour ring on the worldwide feed. The gap
being 1.1% is a measurement; the gap producing zero openings rests on both its
links sharing one young gate, which is a small basis for a general claim even
though the composing argument above holds independently of it. Re-run
`measure_f22.py` on a later window before treating zero as permanent.

---

## F-2026-08-26-07 — a weather warning is not a station that fell silent

§E's *check first, before any code* asked one narrow question — are the
co-located `…SVR`/`…SVS` pairs four radios or one upstream feed? The answer
made the question obsolete. Shipped in v3.2.93.

### What they are

The NWS APRS gateway broadcasts severe-weather products as **ordinary
stations**, not objects: 557 of them in the live registry, one per
weather-service office per product. Their traffic is a message addressed to
`NWS-WARN`:

```
TBWSVR  :NWS-WARN :171915z,SVR_STORM,FLC053{R00AA
CTPSVR  :NWS-WARN :182230z,SVR_STORM,PAC023,PAC047,PAC083{G30AA
ABQFFW  :NWS-WARN :...,FLASH_FLOOD,...
```

`TBW` is Tampa Bay, `CTP` State College, `ABQ` Albuquerque. `SVR` is a severe
thunderstorm warning, `SVS` a severe weather statement, `FFW` a flash flood
warning. Symbol `\T` — thunderstorm — on 209 of the 219 `SVR`/`SVS` ones.

### Why counting them is wrong, not merely weak

Silence detection rests entirely on **cadence**: a station is silent when the
gap since its last packet exceeds 3× its own smoothed beacon interval. These
have no such interval to exceed. They transmit while a warning is in force and
say nothing for the days between.

**Their silence is fair weather, reported to an operator as a regional radio
outage.**

The object exclusion one line above in `silence_cells` already carries exactly
the right intent — *event advisory object — expires by design* — and misses
these only because they arrive as stations rather than objects. A validity
rule enforced at one entrance is not enforced; the fourth time this project
has written that sentence.

### F-25's founding case was this, not co-location

`EN03` — the cell F-25 was written from — appears in the stored history as:

```
EN03  6 stations, all weather products:
      ABRSVR, ABRSVS, FSDSVR, FSDSVS, UNRSVR
```

Aberdeen, Sioux Falls and Rapid City. And the *"two pairs sit roughly a
hundred metres apart"* that F-25 read as co-located sites are each office's
`SVR` and `SVS` **sharing one position, because they are one office**. The
proximity observation was correct and the inference from it was not: these are
not two sites behind one path, they are three offices' expired warnings.

### Measured

Over 14 days of stored snapshots:

| | |
|---|---|
| cell-snapshots touched | **4,073 of 21,865 (18.63%)** |
| emptied entirely | 1,442 (6.60%) |
| silent-station entries removed | 11,571 |
| **had 3+ silent, now under `min_silent = 3`** | **3,640** |

Live at deploy: cells fell 20 → 17, and `DM94` stopped alerting — it had 5
silent stations of which `LUBSVR` and `LUBSVS` were warnings.

**That last row is why this had to land before §D.** Calibrating `min_silent`
and `min_ratio` against a population where 16.6% of candidates are expired
weather warnings would have calibrated against noise, and the calibration
would have looked entirely reasonable.

### The rule matched on the addressee, and why not on the callsign

The tempting test is **"no digit in the base callsign"** — which this project's
own README already states as the way to tell a service addressee from an
allocated callsign, and which is true of all 557. It was measured and
rejected.

2,215 positioned stations in the registry carry no digit, and roughly half are
**real transmitters using tactical names**:

```
SADDLE     I#   South Saddle Mountain Digipeater
HOGBAK-10  L&   STN093 Hogback Mountain LoRa-APRS 433.
EUGENE     /_   PHG7380/W2,ORn-N,EUGENE 13.7V
KYIV-1     /r   Free radio repeater 446.225/434.850
OTISMA     /#   Digi I-Gate WX3in1v1
```

A mountain digipeater going quiet is precisely the news this detector exists
for. The digit rule would silence all of them.

Nor does the callsign suffix work: `STN094` ends in `SVS` and is an operator
in Turkey, symbol `%`, comment *"Op.Volkan"*.

**The digit rule does survive as an independent check**, and it is worth
recording as one: of the 557 caught by the addressee test, **zero** carry a
digit in the base callsign. Two rules derived differently agreeing on the
whole set is the cheapest corroboration available.

`tools/check_event_broadcast.py` holds both directions, and the second is the
one that matters: it fails if someone replaces this with the digit rule,
naming each real transmitter that would be silenced. Verified that way before
being trusted — 7 problems.

### Left open

The ~1,097 positioned tactical-named stations that are *not* weather products
remain in the population. Whether an irregular beacon cadence should weaken a
station as a silence sensor — whatever it is called — is a larger design
question than §E's denominator, and deserves its own finding. The system
already measures the thing it would need: `ema_interval_s`.

Also unaffected: 440 no-digit stations with no position at all (`NTSGTE`,
`WLNK-1`, `AIS`, `EMAIL-2`). They contribute **0%** to silence cells already,
because a station needs a position to be placed in a Maidenhead square. No
rule required.

---

## F-2026-08-26-08 — the ratio counted callsigns while the alert beside it counted operators

§E's denominator, decided and shipped in v3.2.94. It closes the question F-25
opened in v3.2.25 and did not finish.

### Two units in one cell

`few_sites` has qualified alerts on **operators** since v3.2.25 — three SSIDs
of one base callsign are three radios in one shack on one power strip and
cannot fail independently. One line above it, the ratio went on dividing
**callsigns by callsigns**.

So a reader was told *"80% of this square fell silent"* about two operators,
one of whom was still transmitting.

### Measured before deciding

Over 20,423 stored cell-snapshots, with the v3.2.93 weather exclusion applied
first so the population was not the contaminated one:

| | |
|---|---|
| hold more callsigns than operators | **9,047 (44.30%)** |
| on those, mean silent count | 5.96 callsigns → **4.24 operators** |

Live at the time, 13 of 17 cells had `silent ≠ sites`. The plainest:

```
HD53  silent=3 sites=1  ['STN095-D', 'STN095-N', 'STN095-Y']
NK94  silent=6 sites=3  ['STN096-N','STN097-10','STN098-C','STN098-D','STN098-E','STN098-F']
```

`HD53` counted three witnesses. It had one operator's D-Star, DMR and Fusion
ports.

### It is not a discount, and that had to be asserted

The textbook case falls: three radios of one operator, in a cell of three
operators, go from `3/5 = 0.60` — which clears `min_ratio = 0.5` — to
`1/3 = 0.33`, which does not.

But it also **rises**. Two operators in a cell, both silent, is 100% of that
cell's operators however many callsigns sit around them: `0.40` by the old
measure, `1.00` by the new one. Measured live across 17 cells the day it
shipped: **down 4, up 7, unchanged 6.**

`ML88` is the case worth keeping: `0.80 → 1.00`, two sites of two. The old
figure understated it.

`tools/check_silence_ratio.py` asserts the upward direction explicitly,
because a rewrite that can only lower the number has replaced the measure with
a discount and would pass every other assertion in the file.

### What it did not do, stated plainly

On the live snapshot the day it shipped, `threshold_met` went 17 → 17 and
`alert` went 2 → 2. **It changed no alert.** Its value is that the published
ratio now means what it says, and that `min_ratio` can be calibrated in §D
against the unit the alert is actually qualified on. Claiming an alert
improvement from this would be the move F-2026-08-25-04 had to correct.

### What was deliberately left alone

`threshold_met` keeps its raw callsign count. It is what the narrower
definition is measured against, and the entry has carried both since v3.2.25
precisely so the narrowing hides nothing.

`ratio_callsigns` is published beside the new ratio for the same reason:
fourteen days of stored snapshots were computed with the old figure and mean
what they were computed with. `baseline_sites` names the denominator, because
a ratio published without what it divided by is the defect F-2026-08-16-01b
names on the propagation side.

The denominator is accumulated as a set of base callsigns during the walk the
detector already makes — one string split and one set add per station. The
co-location grouping two blocks below is confined to the silent set because it
cannot afford the whole cell; this can, and the comment there says so.

### A measurement error worth recording

Re-deriving the history to answer this, I filtered the v3.2.93 weather
broadcasts out of stored snapshots and then asked how many had alerted with
fewer than three operators. The answer was 2,449 — apparently a live defect in
the `few_sites` demotion.

2,333 of them predated v3.2.25. The remaining **116 were all padded**: a
weather product supplied the third operator at the time they fired.

```
DM73  as stored     : ['ABQFFS', 'STN099-11', 'STN099-3', 'STN100-D']
      owners then   : ABQFFS, STN099, STN100 = 3   -> alert
      after v3.2.93 : STN099, STN100 = 2           -> demoted
```

`ABQFFS` is an Albuquerque flood statement. **The alert threshold was being
cleared by an expired weather product.** So the 116 are not a demotion failure
at all — they are independent evidence for the exclusion shipped an hour
earlier, arriving through a mistake in how I filtered.

The lesson is the applying-a-new-rule-retroactively one: a filter applied to
history answers *"what would this look like now"*, never *"what happened
then"*. Checking the code at the tag deployed on the day — identical to
today's — is what turned an apparent live defect into a confirmation.

---

## F-2026-08-26-09 — §D measured: leave both thresholds alone, and here is what holds them up

F-04 asked whether `min_silent = 3` and `min_ratio = 0.5` are right, having
never been measured against anything. Measured 2026-08-26. **Leave them
alone** — which `NEXT.md` said in advance would be a perfectly good outcome,
and is.

No code change. What follows is the reasoning, because the *reason* they are
right turns out to matter more than the verdict.

### F-04's premise was wrong, and that had to be fixed first

> *"Fourteen days of `silence_history` are available now, so this needs no
> preparation."*

`record_silence_history` stores `[c for c in silence_cells() if c["alert"]]`.
All **21,786** stored rows carry `alert = True`. History holds only the cells
that alerted, so it cannot say what the thresholds **rejected** — which is the
entire question.

Measured against the live registry instead: 204,678 stations, **2,125
candidate cells** with the thresholds opened to `min_silent=1, min_ratio=0.0`.
`silence_cells()` takes both as parameters, so the sweep is direct.

### `min_ratio = 0.5` sits on a quantisation spike

The ratio distribution is not smooth:

```
0.3  ###### 99
0.4  ##     30
0.5  ####### 66      <- spike
0.6  #       1       <- near-void
0.7  #      14
1.0  ######## 106
```

This is arithmetic, not physics. With few operators the ratio takes small
integer fractions: `1/2` and `2/4` both land on 0.50, while 0.60 needs exactly
`3/5`. **53 of the 66 cells at 0.50 are one operator of two.**

So the threshold is a cliff rather than a point on a continuum:

| `min_ratio` | `threshold_met` | `alert` |
|---|---|---|
| 0.49 | 26 | 9 |
| **0.50** | **26** | **9** |
| 0.51 | 17 | 5 |
| 0.60 | 17 | 5 |

A hair's move from 0.50 to 0.51 costs 44% of alerts; everything from 0.51 to
0.60 is the same decision. `min_ratio` is not a dial, it is **a switch that
admits or excludes "exactly half"**.

### But the fragility is benign, and that is the finding

The four alerts a move to 0.51 would remove are not the weak `1/2` cells:

```
FF96   3/6  operators silent, 2 independent gates
KM87   6/12 operators silent, 2 independent gates
PH57   3/6  operators silent
PN26   7/14 operators silent
```

**Half of a populated cell**, not one operator of two. Losing those would be a
real loss. Meanwhile the 53 `1/2` cells never reach an alert at all — they do
not clear `min_silent = 3` on callsigns, or `few_sites` demotes them for
having fewer than three operators.

And lowering to 0.40 would admit `3/7`, `5/11`, `4/10` — under half the cell,
a materially weaker claim.

So 0.5 is the boundary between *"at least half this cell's operators"* and
*"fewer than half"*, which is a meaningful line to draw about a region.

### `min_silent = 3` is doing its documented job

At `(3, 0.5)`: 2,125 cells → **26 clear the thresholds** → **9 alert**. The
qualifiers reject 17 of 26, by `few_sites` (9) and `no_local_path` (7).

Nine of the 26 admitted have fewer than three *operators* — `min_silent`
counts callsigns and `few_sites` requires the same number of operators. That
is not a defect: `threshold_met` is deliberately the raw result so the
narrowing hides nothing, and the narrowing is published beside it. The
pre-filter admits, the qualifier disqualifies, and both are visible.

### The one thing worth carrying forward

**The three gates are coupled, and `min_ratio = 0.5` is only safe because the
other two exist.** Fifty-three cells of a single silent operator sit exactly on
it, held back by `min_silent = 3` and `few_sites` rather than by the ratio.

Anyone who later loosens `min_silent`, or reworks `few_sites`, releases that
mass through a threshold that looks untouched. **Do not change one of the
three without re-running this sweep.**

That is the answer §D was actually worth asking for. The verdict — leave them
alone — was available by guessing; the coupling was not.

---

## F-2026-08-26-10 — the data we removed as a sensor is the correlation we were missing

Prompted by the operator asking whether `leolost2605/emergency-alerts` — a
Vala/GTK desktop app for GNOME, GPL-3.0 — has anything to give this project.

**No code can be taken.** GPL-3.0 into an MIT project is not a licence
question with a workaround; it would relicense everything. Nor is there
technical overlap: Vala, Meson, Flatpak, a Linux desktop target. What it does
have is one architectural idea — a pluggable *provider* abstraction for
official alert feeds — and that idea turns out to point at something already
sitting in our own database.

### The observation

Silence cells are correlated against **USGS earthquakes only** (500 km, 24 h).
An earthquake is a rare reason for a region to go quiet. Severe weather,
flooding and the power failures they cause are not.

And v3.2.93 had just finished *removing* 557 NWS severe-weather broadcasts
from the silence sensor set, because they have no beacon cadence to fall
silent against (F-2026-08-26-07). Their traffic carries everything a
correlation layer wants:

```
CTPSVR  :NWS-WARN :182230z,SVR_STORM,PAC023,PAC047,PAC083,PAC105,PAC123
```

A timestamp, a product type, and FIPS county codes. **The same data that was
noise in the sensor role is signal in the correlation role** — and it is
already arriving, already parsed, already positioned.

### The spatial gate: passed

| | |
|---|---|
| hazard broadcasters carrying a position | 548 |
| distinct Maidenhead cells they sit in | 232 |
| **cells with both a hazard broadcaster and a silence record** | **45** |
| silence snapshots in a field that also carries hazards | **5,245 of 21,671 (24.2 %)** |

Product mix: FLASH_FLOOD 174, SVR_STORM 104, SEVERE_WX 101, **TORNADO 51**,
FLOOD 44, MARINE 34.

Two of the 45 are the cells this whole thread was written from:

```
EN03   632 silence snapshots   hazards ABRSVR, UNRSVR, ABRSVS
DM94   236 silence snapshots   hazards AMAFFW, AMAFFS, LUBSVR
```

`EN03` is F-25's founding cell. `DM94` is the cell that stopped alerting when
v3.2.93 shipped. The offices whose *products* were polluting the sensor set
issue the warnings for exactly those areas.

### The temporal gate: cannot be tested with what we retain

The measurement above uses the **current** warning footprint against fourteen
days of silence. An NWS callsign is reused for every new warning from that
office, so the registry holds one position and one timestamp per office — the
latest. "A hazard broadcaster sits in cell X" is not "a warning was active
while X was silent", and nothing stored can close that gap.

**Stated rather than glossed**, because the tempting move is to report 24.2 %
as if it were a hit rate. It is not. It is the ceiling: no correlation can
exceed it, and the real figure is some unknown fraction of it.

### What that makes the next step

Not a feature. **Record hazard warnings as they arrive** — a small table like
`prop_history`, event-driven, pruned on the same retention window. It changes
no detection, costs one insert per warning, and in fourteen days the temporal
question answers itself. If the answer is near zero the idea dies having cost
a table; if it is not, `cause: "outage"` can become *"SVR_STORM, PAC023,
20 minutes earlier"* the way a quake already does.

### The honest limit on coverage

FIPS codes are US-only and NINA is Germany-only, while this feed is worldwide.
Only 12 of the 72 silence fields carry hazard broadcasters at all. Coverage
would be patchy in exactly the way the Turkey Repeaters DB is — which is fine,
and must be described that way rather than as a general capability.

---

## F-2026-08-26-11 — the table shipped, and the first four rows were unjoinable

Twelve minutes after v3.2.96 went out, the hazard table wrote what it was built
to write:

```
ILXFLS  270545z  FLOOD        cell=""  ILC017,ILC057,ILC125
PAHFLS  280400z  FLOOD        cell=""  ILC059,ILC185,ILC193,INC051,INC129
PAHFFW  261700z  FLASH_FLOOD  cell=""  MOC223
INDFLS  270215z  FLOOD        cell=""  ILC023,ILC033,INC153,INC167
```

Callsign, issue time, product and FIPS counties all correct. **The one field
the table exists for was empty.**

An NWS warning arrives as a **message**. It carries no coordinates — the
office beacons its position in a separate packet. `parse_hazard` read
`parsed["lat"]` off a packet that never has it, so every row landed with no
cell, and `h.cell = s.cell` — the entire reason for collecting fourteen days
of this — would have matched nothing at the end of them.

Fixed in v3.2.97: the position comes from the station record, which is where
it lives. `parse_hazard` now returns `lat`/`lon` as `None` *explicitly* and
says why, so the next reader does not restore the bug by tidying away an
omission that looks accidental.

### How the check missed it, which is the part worth keeping

`check_hazard_record` asserted that rows carry a Maidenhead cell. It passed.
It passed because assertion 7 planted the coordinates by hand first:

```python
for r in rows:                       # plant a position, as a real one has
    r["lat"], r["lon"] = 40.8, -77.9
```

That comment — *"as a real one has"* — is the whole error. It tested the
arithmetic that turns a position into a cell, and never the supply of the
position. **A check asked an easy question and passed**, in a file written
after F-2026-08-25-02 recorded exactly that failure mode, by the same author,
the same day.

The fixture now beacons the office's position the way the feed does, and
asserts the row reaches the writer *with* a position. Verified against the
pre-fix code: 3 problems, naming both the missing supply and the empty cell.

### What it cost, and what it did not

Four rows, unrepairable — they carry no position anywhere and age out with the
retention window. Nothing else: no detection depends on this table and nothing
reads it. The deliberate decision in F-2026-08-26-10 to ship a table that
*decides nothing* is what made a bug in it cost four rows instead of a
fortnight of wrong correlations.

**And the twelve minutes are the finding.** The defect was invisible to the
check, invisible to review, and obvious in the first four live rows. Watching
what a change actually writes, immediately after shipping it, has now caught
two faults in one day — this and the `single_sender` boundary in
F-2026-08-26-05.

---

## F-2026-08-26-12 — §I measured: a per-gate reach map would be 57 gates and a lot of lines

§I proposed mapping each gate's coverage area. It was a draft with nothing
agreed, and the operator raised the objection before any code was written:
beacons tend to enter the internet through the same gate every time, igates
are few, so a "range map" may be a handful of spokes rather than a disc.

**Measured. The objection holds, and by a wide margin. §I is closed.**

### The data

`stations.last_gate` gives, for every positioned station, the gate it last
arrived through — per gate, exactly the azimuth-and-distance sample a reach
map would be drawn from. 176,133 stations carried both.

First hard limit before any geometry: **33,101 gates are named, and only
13,157 have a position of their own.** A map needs a centre; 60 % of gates
cannot be one.

### What the honest population looks like

After dropping T2 backbone servers (F-2026-08-14-41 — *a backbone server is not
a gate*) and any gate whose span exceeds 800 km, which is not terrestrial RF:

| | gates | |
|---|---|---|
| left after exclusions | 8,839 | |
| **one 30° sector only** | **5,027** | **56.9 %** |
| two sectors or fewer | 6,833 | 77.3 % |
| half the compass or more | 356 | 4.0 % |
| nearly all round (≥10/12) | 25 | 0.3 % |

**Gates that could carry an honest map — ≥6 sectors and ≥20 stations: 57.**
Fifty-seven of 8,839, **0.6 %**, on a feed carrying 204,000 stations.

The median gate has **2 stations in 1 sector**. For three gates in four, a
"range map" is one or two lines.

### The exclusion that matters most, and why it is not optional

The best-looking gates by station count were not gates:

```
T2SPAIN2    498 stations  12/12 sectors   1.0 – 19953 km
T2POLC      331           12/12           1.5 – 16747 km
T2TROITSK   175           12/12           0.5 – 15156 km
```

Full circles spanning half the planet, because they are internet aggregation
points. A naive reach map would have drawn its most impressive output for its
least meaningful subjects. Name-matching caught only 6 of them; the 800 km
span test caught **1,433**.

### And the 57 are not a general capability either

`STN101-14`, `STN102-10`, `STN103-3`, `STN104-10` (Austria), `STN105-2/-16/-17`,
`STN106-15` (Germany), `STN107`, `STN108-1` (Iceland). Well-instrumented
LoRa-APRS regions, clustered, not a worldwide property. A feature that works
in three countries has to be described that way, and this project already
carries one of those in the Turkey Repeaters DB.

### The caveat runs against the conclusion, and still does not save it

`last_gate` holds only the LAST gate, so a station heard by three gates counts
once. **The true sector coverage is therefore higher than measured** — the
bias favours §I, not the objection. But even a threefold correction leaves
about 2 %, which is still not a capability, and the measured 0.6 % is what the
data actually says.

### What was already delivered, and what was not

§I's own note said *"RX is measurable and already being measured; TX is not,
and that is a data-availability fact, not an effort one."* That is right, and
the measurement sharpens it: the RX half exists as a **scalar** —
`prop_gate_stats` carries what each gate normally hears, and the propagation
detector has judged against it since v3.2.34.

**What the data cannot support is direction.** The number is there; the map is
not. Closing §I costs nothing that was ever working.

---

## F-2026-08-27-01 — the release archive was missing its licence, and only the comparison found it

v3.2.97 is the first Windows release since v3.2.67, thirty versions earlier.
The artefact was built, smoke-tested, packaged and attached to a draft — and
it was wrong in a way nothing up to that point could have caught.

### What I did instead of checking

Having built a 94 MB binary I had never shipped before, I wrote out three
things for the operator to inspect before publishing: the notes, the size, the
title. The operator's reply was the correction:

> *"bu tür bir dev kontrolü yapmak için tam olarak sen varsın. eski uygun bir
> release'i seçip indirip karşılaştırıp doğruysa taslağı taslak olmaktan
> çıkarman lazım"*

Right, and the reasoning is not about effort. A structural diff of two archives
is something I can do exactly and a person cannot do by looking at a release
page. Handing it over was not caution; it was moving a check to where it could
not be performed.

### What the comparison found

`v3.2.67`'s archive carries four files at its root that mine did not:

```
README.md    42,819
LICENSE       2,312
HELP.html   100,750
aprsconfig.toml.template
```

I had zipped `dist\aprs-agent`, `dist\aprs-agent-gui` and `dist\aprs-agent-web`
and nothing else. **A distribution of MIT-licensed software was about to ship
without its licence text**, and users would have extracted it with no manual
and no annotated config to start from.

Fixed before publishing; the archive now matches v3.2.67's structure exactly.

### And the size difference, which I had recorded as unexplained

61.8 MB → 94.3 MB, and F-2026-08-26 recorded it as unknown because the stale
`dist/` that would have explained it had been deleted in the same session's
cleanup. The published archive answered it immediately: **v3.2.67 was built on
CPython 3.8** — every extension in it is `cp38-win32`.

```
python38.dll   ->  python313.dll        +5.5 MB × 3 targets
(absent)       ->  PIL/_avif            +7.1 MB × 3
pydantic_core  ->  cp313                +4.6 MB × 3
each .exe                               +5.2 MB × 3
```

That is the whole difference, itemised. `requirements-build-win32.txt` pins
3.13, so v3.2.67 predates its own build file — my build follows the pin and
the old one does not. Nothing is wrong; the number just needed the other
archive to read it against.

**The lesson is narrower than "measure things".** I had called it unexplained
while the explanation was one download away, from a public URL, in a file I
had already been told existed.

### Everything else reconciled

161 files exist only in the old archive. Each was checked to a named
replacement: OpenSSL 1.1 → 3, libffi 7 → 8, aiohttp's `_helpers`/`_websocket`
restructured into `_http_writer` and `_websocket/mask`, mypyc's hash prefix
changed, tcl data churn.

**One has no replacement, and calling that "correct" was the wrong word.**

`yarl/_quoting_c.cp38-win32.pyd` shipped in all three targets of v3.2.67. **No
`_quoting_c` ships in v3.2.97 at all.** yarl's URL percent-encoder therefore
runs its pure-Python path where the previous release ran compiled C. That is a
**regression**, not a non-issue, and the first draft of this entry described
the cause while skipping the effect.

The cause: the pinned `yarl==1.24.5` installs as a **pure-Python wheel** on
this environment — `Root-Is-Purelib: true`, `Tag: py3-none-any`, zero `.pyd`
in its RECORD. There is nothing compiled for PyInstaller to collect, so no
change to the spec or the build would recover it. Recovering it means a yarl
version that publishes a cp313-win32 binary wheel.

**Whether it matters, measured rather than assumed.** On the 32-bit build,
pure-Python `URL()` construction:

| | |
|---|---|
| plain API URL | 0.22 µs |
| with query string | 0.19 µs |
| needing escapes | 0.20 µs |
| a Web GUI request path | 0.22 µs |

About 0.21 µs per URL, or 4.5–5.3 million a second. yarl sits on outbound HTTP
(a few calls a minute) and on Web GUI request routing (once per request). It
is not on the APRS ingest path at all. So the loss is real and its cost is
below anything this application can notice — which is the sentence the first
draft should have contained instead of "and that is correct".

And the new archive was checked for what must *not* be in it: no loose `.py`
sources, no real `aprsconfig.toml`, no station database, no logs, no `docs/`.
A shipped config would have carried API keys.

### Documentation audited at the same time

Every cross-reference checked mechanically, because a wrong pointer in a
findings log fails nothing and is believed by the next reader. **71 distinct
`F-2026-*` ids are referenced across the docs and all 71 resolve to a heading**
— no invented findings. Every `check_*.py` on disk has a row in HANDOFF's
guard-rail table and every row has a file. Every constant the docs quote was
compared against the code: `PROP_MIN_SAMPLES` 20, `PROP_GEOMETRY_MIN_SAMPLES`
5, `PROP_MIN_KM` 300, `PROP_MAX_KM` 5000, `min_silent` 3, `min_ratio` 0.5 —
all six agree. `config.VERSION`, the HANDOFF title and its "running" row all
read 3.2.97, and each of v3.2.88 … v3.2.97 is described somewhere.

And the LICENSE, which this entry is partly about: it names **TA3PKS (Burak)**
for the Rust implementation and the extension system, **TA3EKM (Arda Yalın
Özkan)** for the bidirectional AI Gateway, and **TA3HRJ (Erhan)** for the
concept, the Python port and the work since, under
`Copyright (c) 2024–2026 TA3HRJ (Erhan)`. All three, with their repository
links, and now — unlike the first attempt — inside the shipped archive.

---

## F-2026-08-28-01 — the gate that called itself dormant had been shutting off a third of the notes

**Source:** the operator, after DeepSeek republished its pricing table and
asked whether our rule needed changing.

`WebGUI._deepseek_peak_hour()` returned True for UTC 01:00-04:00 and
06:00-10:00 and its own docstring said this:

    this is dormant (never true in practice) until it actually starts,
    at zero cost to check.

There is no activation flag. There never was one. The function fired on the
clock alone, from v3.0.7 (2026-08-04) onward, and this file has been carrying
the proof since 2026-08-14 — the twelve-minute feed gap in F-35 lists
`09:12:12 [station-ai] DeepSeek peak-pricing window - deferring batch` among
the three lines the process emitted. It was quoted there as evidence about the
feed and nobody read it as evidence about the gate.

### What it actually cost, measured

The cost is narrower than "AI assessment was off" and needs saying precisely:
**detection, alerting, notification and every stored row continued normally.**
What the window removed is the AI *note* attached to an episode when the
episode opens.

Measured on the live database, 14 days of retention:

| | |
|---|---|
| silence episode openings | 1,110 |
| openings inside the code's window | **359 (32.3 %)** |
| openings inside the window as now published (Mon-Fri) | 270 (24.3 %) |
| **openings suppressed by the missing weekday clause alone** | **89 (8.0 %)** |
| propagation history rows inside the window | 77 of 238 (32.4 %) |

Episode openings were taken as the first row per cell after a gap of more than
two hours.

### The second error: the published window is weekdays only

DeepSeek's pricing page now reads *"Peak hours are 01:00 - 04:00 and 06:00 -
10:00 UTC, Monday through Friday (all other hours are off-peak)"*, at a flat
50 % off-peak discount. The code had no weekday test, so 14 hours a week were
being blanked against a discount that does not exist on those days. Those are
the 89 openings above: pure loss, nothing bought.

### Why the answer is removal rather than a weekday fix

Thirty days of DeepSeek billing: **$0.36**, over 5,683 requests and 2.19 M
tokens on `deepseek-v4-flash`. The AI Gateway answers about five questions a
day; the rest of that traffic is this background assessment. Running the peak
hours at full rate costs cents a month. The gate was trading a third of the
notes for that.

v3.0.7's own reasoning was sound when written — background AI work is
non-interactive and nothing breaks by skipping it, and it deliberately left
the Gateway's radio replies alone because someone is waiting on those. What it
got wrong was the price of the thing being skipped, which nobody had measured,
and the belief that the code was not yet running.

**Fixed in v3.2.98.** `_deepseek_peak_hour()`, `effective_ai_ok`, the
`peak_skipped` parameter on `_prop_watch` and the station-ai deferral loop are
all gone. `ai_gateway.enabled` remains the one master switch for auto-triggered
AI calls, which is what it was always documented to be.

### What this does not claim

The 359 openings are not 359 wrong verdicts. An episode with no note is an
episode a reader has to judge unaided — the alert, the cell, the ratio and the
history row were all there. No number in this repository is wrong because of
the gate, and none of the propagation or silence measurements recorded in this
file were taken through it.

---

## F-2026-08-28-02 — the service with no receiver gave a signal report

**Source:** the operator, reading fourteen days of DMWGPT's message traffic on
aprs.fi.

2026-08-28 09:04 UTC+2, STN109-7 sent `test.from VK` from Australia. The reply
that went on the air:

    OK STN109-7, receiving you 5x9. Test acknowledged. 73.

DMWGPT has no receiver. That packet crossed the APRS-IS backbone over TCP and
arrived through somebody else's igate. `5x9` is a report on a radio path that
was never measured, sent to the one kind of person who would act on it: an
operator testing that path.

### This is the sign-off finding again, with a different sentence

The system prompt already carries *"do not role-play a QSO - answer as a
service"*, in those words, in the same block that forbids signing with another
callsign. Both were ignored by the model, and the second one had already
produced `73 de TA3HRJ-10 gateway` on 2026-08-21. The conclusion has now been
reached three times and is not in doubt: **where an answer must not contain
something, take it out in code.**

The same window shows the softer version twice more, unfixed and now recorded:

| date | reply | what is invented |
|---|---|---|
| 2026-08-27 | "All systems normal here." | a health claim, while the badge subsystem exists to know that |
| 2026-08-17 | "This is APRS agent STN110." | the SENDER's callsign, as its own identity, with no `de`/`73` cue for `_strip_signature` to catch |

Neither is fixed here. They are named so they are not re-discovered.

### Correction, 2026-08-31 — the second row is not a finding

The operator read the STN110 line as a form of address rather than a claim of
identity, and he is right. Three things say so, none of which was checked when
the row was written:

**The inbound message was the bare string `STN110`** — the sender's own
callsign and nothing else, sent by a station that had been probing what the
gateway knew about callsigns for the previous hour. The natural reply to that
is an acknowledgement naming them back. What is missing from
`This is APRS agent STN110.` is a comma, not a licence.

**Every other self-identification in the same fourteen days is clean**, and
there are five of them: *"Hello! This is an APRS gateway."*, *"I'm an APRS
assistant for ham radio operators"*, *"This is an APRS info service."* The
disputed line is the only one containing a callsign at all, and that callsign
arrived in the packet a second earlier.

**The model gets this construction right elsewhere.** On 2026-08-27:
*"Test from STN109-7 received. This is an APRS info service."* — names the
sender, then identifies itself correctly. That is the same sentence shape,
punctuated.

**And the fix proposed for it would have done harm.** A strip keyed on a
first-person copula plus a foreign callsign would cut
`"STN110, this is the APRS agent"` — ordinary operating practice, and the
correct form of the very thing being flagged. A filter whose false positive is
the right answer is worse than no filter.

So there is no identity fault to fix, and none is planned. The first row —
*"All systems normal here"* — stands as recorded, but its trigger is closed:
test messages have not reached the model since v3.2.98, and no safe pattern
exists for a health claim, which needs a second independent signal the way the
signal report had one. It stays a note, not a work item.


### The fix has two halves

**`_strip_signal_report()`** drops any sentence that both claims to have
received the sender and carries a report token. Both halves are required,
which is what keeps it off the correct answers: *"RST = Readability, Signal,
Tone"* and *"599 is a typical CW contest report"* explain reports without
claiming one, and `"I hear you asking about SWR"` claims nothing. The sentence
is cut rather than the number patched out - "receiving you" with the number
removed is still a claim to have received. An answer that was nothing but the
false report becomes *"Received. Internet-fed service, no signal report
possible."*, because silence would read as a broken gateway.

**`_test_answer()`** takes the test message away from the model entirely. A
test is the commonest thing sent to a service callsign and the one question
where every true fact is already in hand: `packet_parser.parse_packet()` gives
the igate from the q-construct, and whether the sender touched RF at all. So
the answer is built from the packet and states the thing the tester needs:

    Test OK STN109-7, gated by STN111-1. Internet-fed service - I cannot
    give a signal report.

A sender who reached APRS-IS directly (`qAC`/`qAS`, or `TCPIP`) gets *"via
APRS-IS"* and no igate named - naming a backbone server as the station that
heard them would be the same invention in a different place (F-2026-08-14-41
made that mistake once already, one level up).

The trigger is deliberately tight - the message must START with
`test`/`ping`/`deneme` and be 32 characters or less - so *"What is the SWR test
procedure for a dipole?"* is a question and reaches the model like any other.

### `check_signal_report.py`

Fourteen assertions: five phrasings that must be stripped, five correct
answers that must survive untouched, and the test path including the case
where a question merely contains the word. **Seen failing before it was
trusted:** with the strip made a no-op and `_test_answer` forced to `None` it
reports 8 failures and exits 1; against the real code, all clear.

**Shipped in v3.2.98.**

**Correction, 2026-09-29 (F-2026-09-29-01):** `qAS` does not always mean a
direct login. A packet digipeated on RF can arrive stamped `qAS`; the used
hops before the q-construct are what prove RF. Since v3.2.139 such a sender
is answered *"heard on RF, into APRS-IS at <name>"*, and the name is still
not called an igate.

---

## F-2026-08-31-01 — the silence watch died, and for 39 hours nothing said so

**Source:** the operator, looking at a KP23 popup on the map and asking why
the new silence markings carried no AI note.

They carried no note because the loop that writes notes had been dead since
**2026-08-29 16:45:26**, and was found on **2026-08-31 07:40**. Thirty-nine
hours. In that time no silence notification was sent, no propagation opening
was recorded, and no assessment ran.

### Why it looked like a missing note and nothing worse

The map kept showing alerting cells throughout, which is what made this
invisible. Silence cells are computed by `/api/silence` **on request** — they
do not come from the watch loop. And `silence_history` kept filling, because
a **separate** `_persist_loop` writes it every ten minutes; that loop was
alive the whole time. It reads `mgr._silence_ai_notes`, a dict only the dead
loop ever fills, so every row it wrote carried an empty note.

The one table that told the truth was `prop_history`: **frozen at 2026-08-29
14:00**, because the watch loop is its only writer.

| symptom | what it actually meant |
|---|---|
| map still shows alerts | computed per request, independent of the loop |
| `silence_history` fresh | written by `_persist_loop`, which was alive |
| **`prop_history` 41 h stale** | **the watch loop, its only writer, was gone** |
| `/api/silence` → `ai_note: ""` on 13 of 13 alerting cells | the notes dict was never being filled |

### It was not hung, and it did not fail at the provider

Both were checked before anything was changed, because both were plausible.

**The provider is fine.** The exact call `_call_ai_api` makes was reproduced
on the VPS with the live key: `finish_reason=stop`, valid parseable JSON,
`{"cause": ..., "confidence": "high", "summary": ...}`. Nothing in the AI path
was broken.

**It was not blocked.** `py-spy dump` on the live process showed both event
loops idle in `select` and every executor thread parked. Nothing was stuck
inside our code — the coroutine was simply no longer there.

### The two faults that made a silent death possible

**1. The task's reference was thrown away.**

```python
asyncio.create_task(self._silence_watch_loop(config))
```

Nothing holds the returned Task. `"Task exception was never retrieved"` is
emitted from `Task.__del__`, so if the object is never collected the exception
is never reported at all — and three days of journal contained no traceback of
any kind. The loop that survived, `_persist_loop`, was stored as
`app["persist_task"]`. The difference between the two is the whole story.

**2. The scan body was unguarded.**

The `while True:` body held only two narrow `try` blocks — the quake cache
warm and the `_prop_watch` call. Everything between them was bare:
`silence_cells_cached()`, the deaf-feed hold, the alert loop, `_assess_silence`,
the notification send and the digest. An exception in any of those left the
loop for good.

Confirmed structurally: `_silence_watch_loop` contains no `return`, no `break`
and no `raise`, so it had no way to end except by raising.

### The fix, in v3.2.99

`_supervise(task, name)` keeps every long-lived loop in `self._loop_tasks` and
attaches a done-callback that logs the death loudly, with the traceback, at
failure time. **A clean exit is reported too** — none of these loops has a
return path, so returning is as much a fault as raising. Cancellation stays
quiet, because that is shutdown. Applied to all three background loops:
`_silence_watch_loop`, `_monitor_loop` and `_ai_analysis_loop`, which all had
the same shape.

The scan body now sits inside one `except Exception` guard that logs and
carries on, with the pacing `await asyncio.sleep(300)` **outside** it — so a
failing scan waits its five minutes instead of spinning.

**What the fix does not do:** it does not say what the original exception was.
The task was already gone when the dump was taken, and the traceback was never
written anywhere. The next occurrence will be named; this one cannot be.

### `check_watch_survives.py`

Seven assertions across the two faults: a raising loop is reported with its
traceback, a returning loop is reported, a cancelled loop is not, the
reference is held while running and released after, the scan body is one
`except Exception` guard, and the pacing sleep is outside it. The structural
half reads the AST rather than running the loop, which needs a live registry
and feed.

**Seen failing before it was trusted:** with `_supervise` returned to
fire-and-forget and the guard narrowed to a non-matching exception type, it
reports 4 failures and exits 1.

### The lesson, which this repository has now paid for twice

F-35 said: when the feed goes quiet, do not pass judgement — and report the
quiet. This is that one level up. **The watch itself went quiet, and nothing
watched the watch.** A subsystem that cannot say it has stopped is
indistinguishable from one with nothing to report, and the only reason this
was found at all is that a human looked at a popup and asked a question.

---

## F-2026-08-31-02 — the episode came back from the restart; its note did not

**Source:** found while verifying F-2026-08-31-01's fix. The watch was alive
again, and still 7 of 8 alerting cells had no note.

The v3.2.99 restart at 12:04 was followed by three scans — 12:19, 12:24,
12:29 — that between them produced **one** `ALERT` line, for `JP78`. Meanwhile
`/api/silence` reported 8 alerting cells, 7 of them with `ai_note: ""`. The
seven were not going to get one at the next scan either, or ever.

### One checkpoint, two halves, only one of them symmetric

```
_silence_active     saved in _save_uptime  AND  restored in __init__
_silence_ai_notes   saved nowhere               restored nowhere
```

`_silence_active` is restored inside a 30-minute grace window on
`episodes_checkpoint_ts`, and that is right: an episode that was open before
the restart is still open, and should not re-alert. But the note is written
**only when an episode opens**:

```python
for cell, c in alerts.items():
    if cell in self._silence_active:
        continue                     # already alerted this episode
    ...
    note = await self._assess_silence(c, ai_cfg)
```

So a restored episode never opens again, `_assess_silence` is unreachable for
it, and its note stays empty for the rest of that episode's life — however
many days that is. `JP78` had a note because it was the one episode that
actually opened after the restart.

### Why this hid behind the bigger fault

At the earlier 07:50 restart the same day, 13 of 13 alerting cells got notes
within one scan, which read as proof that everything worked. It was not: the
episodes restored at 07:50 came from `_silence_active` as the **dead** loop of
F-2026-08-31-01 had left it, frozen at 2026-08-29 16:45. Thirty-nine hours on,
almost none of those cells were still the alerting ones, so nearly every live
cell counted as a new opening and was assessed. Both measurements are correct;
they differ because one followed a restart of a working loop and the other did
not.

That is worth keeping as a caution about the instrument: **a restart after a
long outage is the one case where this bug is invisible**, and that was the
case we happened to measure first.

### Fixed in v3.2.100

`silence_notes` is written beside `silence_episodes` on the same 60-second
checkpoint, and restored inside the same grace window — a note is a claim
about a live episode and has to go stale with it.

Restored notes are filtered twice: the episode must have come back too, and
the note must be non-empty. A note without its episode is a verdict about
something that is no longer happening, and an empty string restored as if it
were an answer is worse than no restore at all.

### What was deliberately not done

**Propagation notes are left alone.** `_prop_note_cache` has the same shape,
but a prop opening is built from a 30-minute link window and an episode ends
as soon as a scan finds no anomalous links in its region — the exposure a
restart creates is minutes, not days. Named here so the asymmetry is a
decision rather than an oversight.

### `check_notes_survive.py`

Five assertions: the notes are written to the checkpoint from
`_silence_ai_notes`; they are read back inside the same `ckpt … <= 1800`
block; restored notes are filtered against `_silence_active`; empty notes are
not restored; and the meta channel round-trips a notes dict intact through a
real temporary database.

**Seen failing before it was trusted:** with the save pointed at an empty dict
and the restore reduced to `update(notes)`, it reports 3 failures and exits 1.

---

## F-2026-08-31-03 — the published archive was not the tag it was published under

**Source:** the mandatory archive comparison for v3.2.100, doing its job for
the second release running.

The file listings of `aprs-agent-v3.2.97.zip` and `aprs-agent-v3.2.100.zip`
matched exactly: 240 files each, nothing added, nothing removed, and only the
two executables differing in size. That is the expected shape. Comparing
**CRCs** rather than sizes then showed four files differing — the two `.exe`
and the two `_internal/base_library.zip` — and, more usefully, that
`README.md` was **identical** between the two archives.

It should not have been. `git diff v3.2.97..HEAD -- README.md` reports 14
insertions and 2 deletions.

### Which tree the artefact actually came from

| | bytes | matches the published v3.2.97 archive? |
|---|---|---|
| `git show v3.2.97:README.md` | 45,854 | **no** |
| `git show HEAD:README.md` (v3.2.100) | 46,600 | **yes**, after CRLF normalisation |

So the archive published as v3.2.97 was packed from a working tree that already
carried a README commit made *after* the `v3.2.97` tag. The artefact and the
tag describe different trees.

### Why this matters even though nothing in it was wrong

The README in that archive is not incorrect — it is the *better* one, the
corrected release note. Nobody was misled by its contents. What was lost is
reproducibility: `git checkout v3.2.97 && build` does not produce the file that
was published under that name, and there is no record saying so. A tag whose
artefact cannot be rebuilt from it is a tag doing half its job, and the gap is
invisible unless someone compares the artefact to the tag rather than to the
previous artefact.

This is the same shape as F-2026-08-27-01 — an archive that looked complete and
was not — caught by the same step, one layer deeper. The comparison found the
missing licence by listing; it found this only by CRC.

### What was done

- `docs/RELEASE-HOWTO.md` now says to compare **CRCs, not sizes**, and adds a
  step: check every shipped file against `git show <tag>:<path>`. Build from a
  clean checkout of the tag, or state in the release notes that you did not.
- The same file's build step said "three target folders" and named the Desktop
  GUI, a month after v3.2.97 dropped it. Corrected against the published
  archive, which is the authority.
- **v3.2.100's archive was verified against its own tag before publishing**:
  all four shipped root files match `git show v3.2.100:`, the working tree
  carried nothing but an untracked release-notes draft, and the built
  executable reports `3.2.100` from its own `/api/info`.

### Not claimed

No attempt was made to reconstruct exactly which commit the v3.2.97 archive was
built from beyond the README, and the published artefact is **not** being
replaced. It works, it is signed for by its checksum in
`docs/RELEASE-v3.2.97-draft.md`, and rewriting release history to fix a
provenance note would cost more than it buys.

---

## F-2026-09-01-01 — the Messages panel is twelve minutes long, and the gateway is never in it

**Source:** the operator — the panel is of little use with the world feed
on, and DMWGPT's own traffic is not kept.

Measured on the live app rather than estimated:

| | |
|---|---|
| ring size | 400 (`_MSG_BUFFER`, in memory) |
| what 400 covers on the world feed | **12.0 minutes**, at 33.3 messages/minute |
| of those 400, involving the gateway | **0** |
| of those 400, involving the operator's own prefixes | 7 (1.75 %) |
| busiest addressees in the sample | OTA 47, BLN0 19, RGSTRY 15 |

So 98 % of the panel is other people's traffic and the one conversation the
service actually owns is the one it never holds. A restart empties it as well
— three restarts on 2026-08-31 demonstrated that at some length.

### Raising the buffer is not the fix, with numbers

400 → 4000 buys 120 minutes instead of 12. It is still evicted, still lost on
restart, and `/api/messages` then ships **2 MB** of JSON per poll instead of
200 KB. Ten times the cost for the wrong axis: the problem is composition, not
size. Turning the world feed off is not the fix either — the silence map and
the propagation detector are built on it.

### What is stored, and why not everything

| scope | rows/day | 14 days |
|---|---|---|
| everything | ~48,000 | **~336 MB** |
| station filter (`allowed_callsigns`) | ~840 | ~6 MB |
| the gateway's own conversation | ~20 | **~140 KB** |

The gateway's traffic is kept unconditionally — it is the service's own record
and it costs nothing. Anything touching the station filter is kept too. The
rest is not, and disk is the smaller of the two reasons: **a searchable
fourteen-day archive of third parties' messages is a different object from a
map of their positions.** That is a decision, not an oversight, and it is
recorded here as one.

A filter of `*` is ignored for this purpose, and `message_history` carries a
hard cap of 20,000 rows on top of the fourteen-day window, so no filter
however broad can grow it without limit.

### Shipped in v3.2.101

`station_db.record_messages()` / `read_messages()`, written from the
`_persist_loop` tick that already carries the other histories, taken by swap so
the ingest path never waits on SQLite and put back on failure rather than
dropped. `/api/messages?kept=1` serves the table, merged with anything still
waiting for the next tick — a view whose promise is that nothing is lost cannot
have a one-minute hole in it. The panel gains a source selector: *Live feed*
(the ring, unchanged) or *Kept (14 days)*.

Two things were caught while building it and are worth keeping:

- **The kept view must not refetch on every live push.** It would query the
  table 33 times a minute for a view that changes a few times a day. Coalesced
  to 15 s.
- **The scope test must not read the config per message.** `get_config()`
  re-reads and re-parses the 18 KB TOML from disk on every call, and this runs
  once per message on the ingest path — the path F-35 is about. Cached for five
  seconds, the same interval and the same reason as the AI gateway's
  `_live_config()`. Measured: 500 messages now cost **one** config read.

### `check_message_history.py`

Twelve assertions: the gateway, its aliases and both ends of the station filter
are kept; unrelated world traffic is not; a filter of `*` does not invert that;
the round trip through SQLite returns the rows intact and oldest-first; the same
message gated twice is stored once; and the row cap holds.

**Seen failing before it was trusted:** with the scope reduced to `return True`
and the row cap removed — the naive "just store the messages" version — it
reports 4 failures and exits 1.

---

## F-2026-09-06-01 — the Stop button worked, the request arrived, and the answer was a lie

**Source:** the operator, reporting that the Stop button did not work on the VPS admin panel.

Four `POST /api/stop` requests, all answered **200**. Three minutes after the
last one `/api/status` still said `running: true` and the packet counter was
still climbing.

### Three explanations eliminated, each with evidence

**Not the frontend.** `git diff v3.2.100..v3.2.101 -- static/index.html` is
confined to the Messages panel: the source selector, two i18n entries,
`msgSrc()`, `fetchMsgs()`, `onMsgs()`. It touches no start/stop handler, no
status label, no WebSocket code.

**Not the same-origin middleware,** though it can produce exactly this
symptom and was worth testing. Probed on the VPS with proxy-shaped headers:
`Origin: https://aprsagent.com` with `Host: 127.0.0.1:8080` is refused **403**,
while the same Origin with the Host preserved is **200**. The admin vhost sets
`ProxyPreserveHost On`, so it takes the second path — and the Apache log
confirms it: every stop request logged 200, none 403.

**Not the UI failing to update.** The counter climbing is a claim about the
agent, not about the label.

### What the facts then forced

- `_agent_main` has no `await` before `await self._stop_event.wait()` — only
  `create_task` calls. So it was parked there.
- The agent loop was **alive and working**: packets were being ingested
  throughout.
- A callback scheduled with `call_soon_threadsafe` on a live loop runs.

Therefore `Event.set()` executed and `_agent_main` was still waiting — so **the
Event that was set is not the Event that was awaited**.

### How the two can differ

`_run_agent` builds a new `_agent_loop` and a new `_stop_event` on every call,
and sets `running = True` only *after* it has loaded the config. `start()`
guarded on `running` alone, so a second start was admitted in that window. The
second `_run_agent` replaces both attributes; the first `_agent_main` has
already evaluated `self._stop_event` and is parked on the previous object,
which nothing will ever set again. The receive loop is never cancelled,
`running` never returns to False, and the interface is told `ok`.

**The exact sequence that opened the window on the day was not captured**, and
is not claimed here. The window itself is in the code and is enough.

### The fix, in v3.2.102

- `start()` refuses while `self._thread` is alive, not merely while `running`
  is True. The thread exists for the whole of the agent's life; `running` does
  not.
- `stop()` reports whether it could *signal*, and says out loud when it cannot
  — a missing loop or event, or a loop that refuses work, were all silent
  before.
- `/api/stop` then **verifies**: it waits up to 8 s for `running` to fall and
  answers `{"ok": …, "running": …}` about the agent rather than about a
  scheduled callback. On failure it logs `STOP DID NOT TAKE` and calls
  `_log_stop_diagnosis()`, which reports from inside the agent loop whether
  the stop event is set and what tasks are still alive — the two facts that
  cost a live process dump and a chain of deduction to establish this time.
- The buttons act on the answer: a refused start or a failed stop re-enables
  its button and writes a line to the log instead of leaving a dead control.

### A process note worth keeping

The frontend edit for this fix **shipped a syntax error into the local build**:
a `
` inside a JS string became a real newline, and the whole script failed
to parse. Reading the diff would not have caught it and did not; loading the
page in a browser did, in one look. Frontend changes get opened, not just
diffed — and `typeof someFunction` in the console is what distinguishes a live
parse error from stale console history.

### `check_stop.py`

Seven assertions across the two halves: stop on a stopped agent is False; stop
with nothing to signal is False *and says so*; stop against a closed loop is
False and names it; a working stop still signals the event and reports True;
start is refused while running; **start is refused while a previous thread is
alive but `running` is not yet True** — the window this finding is about; and
an idle manager still starts.

**Seen failing before it was trusted:** against the pre-fix `start()` and
`stop()` it reports 3 failures and exits 1, including the startup-window case.

---

## F-2026-09-06-02 — "TA*" means Turkish stations, and it also means TACTICAL

**Source:** reading the first three minutes of message history that v3.2.101
ever wrote, rather than trusting the check that had just passed.

```
14:45  STN112-1    -> BLN2LOCAL   Save lives, stay at home! ...
14:48  STN112-1    -> BLN1LOCAL   Keep your distance ...
14:48  STN113-7   -> TACTICAL    STN113-7=MPSar
```

The third row is American traffic. It was stored because the operator's
station filter is `TA*` and **TACTICAL starts with TA**. It is a group
addressee, not a Turkish station.

### The verification shared the code's blind spot

The leak test written for that deploy asked `startswith(("TA","TB","TC","YM"))`
— the same assumption the code makes — and reported *"kapsam disi sizan satir:
0"*. It was reading the rows by eye that found it. A check written from the
implementation cannot catch an error in the implementation's premise, and this
one is a small monument to that.

### The same prefix is applied in four places

A wildcard is a prefix, and a prefix cannot tell a callsign from a group name.
The digit can: every amateur callsign carries one in a fixed position, and
TACTICAL, ANSRVR, BLN2LOCAL, TABOR, KTB7, 3X7, TAT and TX7 do not.
`looks_like_callsign()` now lives in `packet_parser` beside the rest of the
identifier knowledge, and three of the four sites use it:

| site | what the prefix decided | fixed |
|---|---|---|
| `_msg_kept` | what is archived for fourteen days | yes |
| AI gateway whitelist | **who gets answered** — a provider call and a transmission each time | yes |
| `_matches_feed` | what may count as a station that fell silent | yes |
| `aprs_connection` `p/` filter | what APRS-IS sends us | **no, deliberately** |

The fourth is the network's own filter syntax and cannot express "must contain
a digit". Narrowing it locally would mean asking the server for less than we
want and then discarding the difference twice.

The whitelist case is the one with a price attached: before this, a station
calling itself `TACTICAL` passed a `TA*` whitelist and would have been
answered.

The sensor case is **F-2026-08-26-07 arriving through a different door**. That
finding removed weather broadcasts because a warning has no beacon cadence to
fall silent against; a group addressee has none either, and the filter was
letting it in.

**An exact filter entry is honoured as written in all three.** Naming an
identifier is meaning it — an operator who writes `TACTICAL` gets TACTICAL.

**The gateway is matched by name, not by the filter**, which matters here:
`DMWGPT` is not callsign-shaped either, and must never need to be.

### Not repaired

The one stored TACTICAL row was left in place. It ages out with the fourteen-day
window and rewriting live history to remove a single row nobody will read costs
more than it buys.

### `check_callsign_shape.py`

Eleven assertions: nine real callsigns pass, including two-character prefixes
and SSIDs; eleven group and object identifiers are rejected; the live TACTICAL
case is no longer archived; a genuine TA station still is; the gateway is still
kept despite its name; exact entries are honoured in both the history and the
sensor filter; the whitelist's wildcard branch consults the shape while its
exact branch does not; and `aprs_connection` is asserted **not** to have been
changed.

**Seen failing before it was trusted:** with all three sites reverted to
prefix-only matching it reports one failure per site — 3 failures, exit 1 —
and passes again when they are restored.

**Shipped in v3.2.103.**

---

## F-2026-09-07-01 — the packet counter overflowed on a phone, and the emulator says it should not

**Source:** the operator, from an iPhone: the bottom band overflows once the
packet count passes a million.

### What was ruled out, with numbers

The value and the layout were reproduced exactly — `3706804` in the Packets
cell, the same nine cells, the Last Heard strip populated — at three
viewports in Chromium:

| viewport | text width | cell width |
|---|---|---|
| 375 × 812 | 54 px | 94 px |
| 430 × 900 | 54 px | 108 px |
| 430 × 700 | 54 px | 108 px |

- **Digit count does not change the layout.** Six to ten digits measured 46 →
  77 px against a fixed 94 px cell; the bar stayed three rows and 136 px tall
  throughout. `flex: 1 1 22%` wraps on the percentage basis, not on content,
  so four cells per row regardless.
- **No overlap.** The message list ends exactly where the bar begins, with and
  without the Last Heard strip.
- **No horizontal overflow.** `scrollWidth == innerWidth`.
- **The Last Heard strip's clipped right edge is deliberate** —
  `.heard-bar{overflow-x:auto}`, a scrollable strip, not a fault.

So the layout is not geometrically over-committed. Something on the device is
drawing the text larger than the CSS asks.

### The hypothesis, stated as one

**iOS Safari text autosizing.** Safari inflates text it judges too small for
its container; 14 px monospace numerals in a wrapping flex row are the shape
it targets. Chromium does not implement it, which is why an emulator cannot
show this. The property that disables it, `-webkit-text-size-adjust`, was
**absent from the stylesheet entirely**.

Supporting but not conclusive: in the operator's screenshot the digits are
visibly larger relative to their labels than the same values render here.

**This is not confirmed.** It cannot be, with the tools on this machine. The
fix was shipped on the operator's instruction with that stated.

### Three changes, none of which can cost anything

1. `html{-webkit-text-size-adjust:100%;text-size-adjust:100%}` — the sizes here
   are chosen; the browser may not second-guess them.
2. `.stat-bar .v{white-space:nowrap}` — the labels already had it, the values
   did not. A wrapped number doubles its cell's height and pushes the whole
   band into the list, which is the worst available failure and was one
   unlucky font metric away.
3. Mobile gets the desktop's own proportions back: `.cell.diag` 19 %,
   `.cell.pk` 25 %. The desktop rules already give Packets more room
   (`flex:1.4`) and diagnostics less (`flex:.6`), and the mobile override
   erased both with `!important` — **the widest number in the bar was given
   the same column as "Sent"**. 19+19+19+25 = 82 % keeps four on the first row,
   so the 4+4+1 pattern is unchanged.

Measured after: at 430 px the Packets cell went 108 → 127 px, at 375 px
88 → 111 px, the bar height did not move, and an eight-digit value fits with
49 px to spare.

**Shipped in v3.2.104.** Confirmation is the operator's phone, and nothing
else can supply it.

### Correction, 2026-09-07 — change 3 made it worse and is reverted

The operator's next screenshot showed it worse, and he was right.

Widening the Packets column gave the first row 19/19/19/25 while the second
row kept 22/22/22/22, so **the vertical rules between the two rows no longer
lined up** and the bar stopped reading as a grid. The number fitted better and
the thing it sat in looked broken — a straight loss, because nothing was
measured to be overflowing at that width in the first place.

Reverted in **v3.2.105**; all cells are the same width again, verified by
measuring the cell edges of both rows: `108, 215, 323, 430` in each, identical.

**Changes 1 and 2 stay.** `text-size-adjust` and `white-space:nowrap` cost
nothing, cannot misalign anything, and are the two that address the reported
symptom if the hypothesis is right.

**What this cost me to learn:** I shipped a layout change on the strength of a
measurement that said the *number* fitted better, without measuring the thing
a reader actually looks at — whether the columns still line up. A stat bar is
read as a table, and alignment is most of what makes it one. The operator saw
it in one glance from a photograph.

### Second correction, 2026-09-07 — it was never about the digits

The operator pointed out that the table used to be two rows, not three, and sent a screenshot from ~2026-08-14 to prove it. He was right,
and the whole investigation above was aimed at the wrong quantity.

Diffed against `7ed9ec5` (2026-08-14), the file differs in exactly two ways:

```
then : rx tx err pk stations       calls uptime lifetime   8 cells = 4+4   = 2 rows
now  : rx tx err pk heard registry calls uptime lifetime   9 cells = 4+4+1 = 3 rows
```

**`5717bcf` (2026-08-17) split `Stations` into `Heard` and `Registry`** — for
a good reason, recorded in its own message: the old counter reset on every
restart and read 1,641 twenty seconds after a deploy while the registry held
175,000. But the ninth cell pushed `Lifetime` onto a row of its own.
`flex: 1 1 22%` has been unchanged since 2026-07-19 and wraps on the
percentage, not on content — **digit count cannot move it, and never could.**
The association with a million packets was a coincidence of when it was
noticed.

The second difference, which I missed on the first pass and the operator had
to ask for: **`28a7c1c` (2026-08-16) hid the module badge row below 700 px**,
reasoning that "which extensions are running is operator detail, and the map
is why a visitor is there". True of a visitor; the admin panel is exactly
where that question is asked, and the media query could not tell the two
apart.

### Fixed in v3.2.106

Nine cells cannot make two rows of four, so on a phone **Registry gives up its
column and rides in the Heard cell** as `14842/233750`, labelled
"Heard / Registry" — both numbers kept, which is what the split was for.
12 px type and no spaces around the slash: measured at 375 px, the worst case
tried was a seven-digit registry, `14842/1233750`, at 83 px in a 94 px cell.
Eight cells, two rows, and the rows' cell edges identical at
`94, 188, 281, 375`.

The badge row is restored for the operator and stays hidden for visitors:
`body.public .mod-status{display:none}`. Verified both ways in one page —
`flex` on the admin body, `none` with `body.public`.

**And the JavaScript was broken a second time by the same kind of edit**: a
`//` comment appended after a statement swallowed the rest of the line, which
held four more statements. Caught by `typeof onStats === 'function'` in the
console, not by reading. Single-line JS in this file is edited by putting
comments on their own lines above the code, never after it.

---

## F-2026-09-07-02 — the exception that killed the watch, found by asking about a number

**Source:** the operator, asking why the error count was so high. The stat
bar read **337 errors** over one nine-hour uptime.

Two separate faults, one of which had been open since 2026-08-31.

### Most of the 337 were not this process's errors

`_count_log_lines()` matched `error|fail|fatal` against **every line of the
Live Log**, and the Live Log carries the packet feed as well as this process's
own output. A station whose comment says *"Failsafe test beacon"* raised the
operator's error counter.

Measured on the live agent: **65** error-shaped lines in journald over the
process's lifetime against **337** on the badge. The ~272 difference is other
people's text. Packets are now skipped by their `[logger] ` marker; untagged
real errors like `Read error from APRS-IS` are still counted, which a tag test
would have lost.

### The 65 that were real named the thing we could not name

```
28  [telegram] poll error          network timeouts, benign
12  [silence] scan failed          v3.2.99's guard, doing its job
 1  [prop] history write failed
```

The twelve carry this:

```
RuntimeError: <asyncio.locks.Lock object at 0x7fefd48d1f60 [locked, waiters:1]>
is bound to a different event loop
  File "web_gui.py", line 1030, in _silence_watch_loop
    cells = await silence_cells_cached(...)
  File "web_gui.py", line 239, in silence_cells_cached
    async with _cells_lock:
```

**`_cells_lock` was a single module-level `asyncio.Lock` used from two event
loops** — the aiohttp app's and the agent thread's. In CPython 3.10 a Lock
binds to the first loop that uses it and raises for every caller on any other.
`cells_warm_task` runs at app startup on the web loop, so it always bound
there first and the agent's silence watch always lost.

It fired only twelve times in nine hours rather than on every scan because
most scans return from the cache before reaching the lock; only a stale cache
gets that far.

**This is almost certainly what killed the watch outright on 2026-08-29.**
F-2026-08-31-01 recorded that the exception could not be named because the
task was gone before anyone looked, and said "the next one will be named".
The guard shipped in v3.2.99 is what turned a silent death into a logged line,
and the logged line is this. That open question is now closed.

### Fixed in v3.2.107

One lock per running loop, in a dict keyed by the loop, pruning entries whose
loop has closed so a restarted agent does not accumulate them. Two loops can
now rebuild the cache concurrently, costing one extra 0.3–0.9 s scan in a
thread with the cache correct either way — against a scan that does not happen
at all, not a close call.

`_slim_lock` was checked and left alone: line 2520 is its only caller and it is
on the web loop, which its own docstring already says.

### `check_cells_lock.py`

Six assertions: the first loop acquires it, a second loop in another thread
acquires it too, three callers on one loop still serialise, the loop table
stays small, a packet saying "failed" is not counted, and four real log lines
are — including an untagged one.

**Seen failing:** with the packet skip removed it reports both counter
assertions failing (3 of 3 packets counted, 7 of 4 errors); with the lock
shared it exits 1.

**And a limit worth recording:** the *behavioural* half of the lock test
**cannot fail on this machine**. CPython 3.13 no longer raises on a cross-loop
Lock; the VPS runs 3.10, which does. So the lock is also asserted
structurally — `_get_cells_lock` must fetch `get_running_loop()` and key by
it — and that assertion does fail against the shared version on any
interpreter. A check that can only pass on the machine it is run on is not a
check, and this one says so out loud.

---

## F-2026-09-10-01 — the agent could not see its operator's own hotspot

**Source:** the operator, while trying to reach the AI gateway from DMR. His
SharkRF openSPOT4 beacons every ten minutes and is plainly visible on aprs.fi,
and it was nowhere in this agent's feed.

### Measured

| window | login callsign | `TA3HRJ-1>` packets |
|---|---|---|
| 18:09 → 23:25 (5 h 15 min) | `TA3HRJ` | **0** |
| 23:35 → 23:37 (2 min) | `TA3HRJ-9` | **1**, 51 s after the restart |
| 23:41 → 23:52 (11 min) | `TA3HRJ-5` | 1, on schedule |

Not a feed problem: 12,984 packets arrived in the first two minutes of the
second window and 52,607 in the third, and every other SSID of the same base
callsign was present throughout — `TA3HRJ-12` via `qAC,T2CHILE`, `TA3HRJ-8`
via `qAR,STN114-4`.

The only thing that differed was the q-construct:

```
TA3HRJ-1>APOSB4,TCPIP*,qAS,TA3HRJ:@…SharkRF openSPOT4
                       ~~~~~~~~~~ and the agent was logged in as TA3HRJ
```

**APRS-IS does not deliver a packet to a connection whose login matches the
callsign in that packet's q-construct.** The hotspot and the agent were logging
in under the same callsign, so the server treated this connection as the
packet's own origin and withheld it. Nothing errors, nothing is logged, and the
station is simply absent — from the map, from silence detection, from the
registry.

### Why this is a finding and not a configuration note

It defeats every instrument here. The station is not filtered, not rate-limited
and not rejected — it never arrives, and `full_feed = true` does not help
because the suppression happens before any filter. Only the operator can
notice, because it is his own second device: nobody else's feed is missing
anything, so no comparison reveals it.

### A claim that was made mid-investigation and is wrong

It was argued that moving the login to an SSID would break the Fixed Beacon's
own-ingest path — that `_OWN_BEACON_RE`'s comment, *"never echoed back by
APRS-IS"*, was only accidentally true and depended on the login matching the
beacon's SSID.

**Measured and false.** Under login `TA3HRJ-9` a beacon was sent (journald:
one `beacon sent`) and did not come back (`TA3HRJ-5>`: zero). Our own
injections always carry our own login in their q-construct, so they are
suppressed back to us whatever SSID we use. That comment is robustly true and
depends on nothing.

The live login was moved to `TA3HRJ-5` anyway — matching the Fixed Beacon's own
SSID, which is the identity this station already advertises
(`APRS-Agent iGate | DMWGPT AI gateway`). That was the operator's reasoning,
about identity, not the invented technical one.

### The fix

`aprs_connection` prints its login callsign at startup — previously the value
appeared nowhere in the journal — and warns when that callsign carries no SSID,
a bare base callsign being exactly what a second device picks by default.
`calculate_passcode()` strips the SSID, so following the advice costs nothing.

The same reasoning is now in `aprsconfig.toml.template`, which ships in the
release archive and so reaches other operators, who cannot be told this in a
chat.

### `check_login_collision.py`

Five assertions: the login is stated at startup with and without an SSID; a
bare callsign warns and the warning names it; three SSID'd logins stay quiet;
and the passcode is identical across `TA3HRJ`, `-5`, `-9` and `-15`, which is
what makes the advice free to follow.

**Seen failing:** with the SSID test short-circuited it reports the
bare-callsign assertion failing and exits 1.

**Shipped in v3.2.108 — and the line did not reach the journal.**

### Correction, 2026-09-10 — the fix wrote to the wrong stream

`_run_agent` replaces `sys.stderr` with the browser's Live Log queue *before*
the APRS-IS connection is opened, so `print(..., file=sys.stderr)` inside
`start_server` never reaches journald. The whole point of the line was to be
readable from `journalctl` months later, and after deploying v3.2.108 it was
not there:

```
$ journalctl -u aprs-agent --since '1 min ago' | grep 'aprs-is] login'
(nothing)
```

This is the same trap `_log_both` exists for, and the same one that hid the
same-origin middleware's refusals earlier in this cycle: **while the agent is
running, stderr is the Live Log, not the journal.**

Fixed in **v3.2.109** by writing to both streams, and `check_login_collision`
now asserts the journal stream separately — it fails against exactly what
v3.2.108 shipped.

---

## F-2026-09-10-02 — asked where it was, the gateway said it did not know, and it did

**Source:** the first end-to-end message ever to reach DMWGPT from a DMR
hotspot, four minutes after F-2026-09-10-01 unblocked the path.

```
00:10:46  RX from TA3HRJ-1: Time, date and my location?
00:10:55  TX to TA3HRJ-1: 22:10 UTC 2026-09-09. Your position not available via APRS --
00:11:00  TX to TA3HRJ-1: here; check local digi or aprs.fi for last beacon.
```

The time was right. The position was wrong — not stale, not approximate,
**absent**, while `TA3HRJ-1` had beaconed four minutes earlier and its
coordinates were in the registry the gateway reads.

### The template refused a question it could answer

`_self_lookup()` gates on a topic word (`WHERE`, `LOCAT`, `KONUM`, …) and then
requires a **callsign in the message text**:

```python
found = _CALL_IN_TEXT.findall(text)
if not found:
    return None          # -> falls through to the model
```

*"my location"* names nobody, so the lookup declined and the question reached
the model, which then answered correctly for a model: it has no registry and
said so. The failure is not the model's. It is that the packet header already
carried the answer to "who is asking" and the template did not use it.

This is the shape the gateway's other deterministic answers already have —
`_test_answer` reads the sender from the packet, `_wx_lookup` falls back to
"your last position" — and `_self_lookup` was the one that did not.

### The rule, and why it is narrow

First person only. `_SELF_IN_TEXT` matches *my location / position / QTH /
grid / locator / beacon*, *where am I*, *where I am*, and the Turkish
*konumum*, *neredeyim*, *benim konum*, *son konumum*, *nerede oldugumu*.

It deliberately does not match *"where is the nearest digi"* or *"my antenna is
broken"*. Answering the first with the asker's own coordinates would be worse
than declining, and the second is not a location question at all — both were
made assertions in the check rather than left to judgement.

The lookup now takes the sender's **full** callsign, not just the base, so an
answer about `TA3HRJ-1` is about `TA3HRJ-1` and not about whichever SSID the
registry happens to return first.

### `check_selflookup.py`, five cases added

Three that must now be answered from the registry — `Time, date and my
location?`, `Where am I?`, `Konumum nerede?` — and two that must still reach
the model: `Where is the nearest digi?` and `My antenna is broken`. The
existing five cases were left untouched and still pass.

**Seen failing:** with the first-person branch short-circuited it reports
**9 failures** across the three new cases — model consulted, no position, no
age — and passes again when restored.

### An editing note that cost four attempts

The pattern was written three times before it was right. A `` carried
through a shell heredoc into Python arrived as a literal **backspace byte**
(``), and the compiled regex matched nothing at all while *looking*
correct in the file. It was caught by printing `re.compile(...).pattern` and
reading the repr, not by reading the source. Regexes edited through that path
get their backslashes built with `chr(92)` instead of typed.

**Shipped in v3.2.110.**

---

## F-2026-09-10-03 — the answer chain stops at the first match, so a compound question is half answered

**Not fixed. Recorded as a limit so it stops being rediscovered one sentence
at a time.**

`handle()` tries the deterministic answers in order and returns on the first
one that produces text:

```
_test_answer  ->  _self_lookup  ->  _wx_lookup  ->  the model
```

Whichever fires first is the whole answer. Everything else the message asked
is discarded, because the chain has no way to answer part of a question.

### Seen twice in one evening, in both directions

Asked *"Time, date and my location?"* by `TA3HRJ-1`:

| version | what came back | what was lost |
|---|---|---|
| v3.2.109 | `22:10 UTC 2026-09-09. Your position not available via APRS…` | the position, which was in the registry |
| v3.2.110 | `TA3HRJ-1: 38.455,27.107 (KM38nk) 4min ago via TA3HRJ.` | the time and date, which are free |

The second is the better answer and still only two thirds of the question.

**This predates v3.2.110.** `_wx_lookup` has the same shape — *"hava nasil ve
saat kac"* has always returned only the weather. What v3.2.110 changed is how
often the chain terminates early, by widening the set of questions
`_self_lookup` claims. The defect was made visible, not created.

### Why the obvious repairs were rejected

- **Prepend the time when the question mentions time.** A patch shaped like
  the one sentence that revealed it. It does nothing for *location + weather*,
  *SWR + my location*, or any other pair, and each would want its own branch.
- **Hand the facts to the model and let it answer everything.** This is the
  one that would work, and it costs the guarantee the whole day was spent
  building: `_station_answer` writes the age and the source as fixed fields
  precisely so no model has to be trusted with them. A coordinate that passes
  through a paraphrase is a coordinate nobody can check afterwards.

### What a real fix looks like

Composition rather than a longer cascade: collect every applicable
deterministic fact, ask the model only about the residue, and join the two
without letting any fact pass through the model's wording. That is a design,
not a patch, and it needs measurements nobody has taken — how common compound
questions actually are on APRS, and whether two topics are readable inside the
186-character budget at all.

Left for a session that wants to do it properly.

**Measured, 2026-11-01 (F-2026-11-01-01):** no outside user asked a compound
question in 84 questions; not built, the limit stands.

---

## Not findings

Kept here so they stop being re-discovered:

- **Noise at a wide-net detector is not a bug.** Quake correlation deliberately
  reports anything within 500 km and 24 h and leaves the judging to a reader.
  Nine unrelated matches in one day is that design working. The defect was the
  map popup showing a magnitude and a distance with no time offset — the
  presentation layer, not the threshold.
- **A single long link is not an opening**, and no amount of plausibility
  changes that. Two distinct senders in one field is the finding.


---

## F-2026-09-15-01 — the registry flush held the database for up to eighteen seconds, and writes that waited five were dropped

**Fixed in v3.2.112.** The cause of the long lock is not fixed; see the last
section.

### What was being lost

Over seven days the journal logged **247** propagation openings and
`prop_history` held **234** of them. The 13 missing are exactly the 13 lines
reading `[prop] history write failed: database is locked`, each landing about
six seconds after its `OPENING` line. A lost opening is absent from the map
timeline and from `find_prop_event`, so its evidence bundle cannot find it.

### Why

`save_sqlite` flushes the station registry once a minute, and it does so by
rewriting every row in one transaction. Timed on a consistent copy of the live
database, 252,427 rows:

| run | write lock held |
|---|---|
| 1 | 14.79 s |
| 2 | 18.24 s |
| 3 | 9.95 s |

Python's `sqlite3.connect` waits **5 seconds** for a lock by default, and 14 of
the 16 connections in `station_db.py` used that default. Any write that arrived
inside the flush window gave up. The database runs in rollback-journal mode, so
there is no reader/writer separation to soften it.

### What changed

- **One `_connect` helper opens the database, with a 60-second busy timeout**:
  more than three times the longest flush measured. All sixteen call sites use
  it. `record_messages` and `read_messages`, the two that already waited, move
  from 120 s to the same 60 s.
- **Three reads came off the event loop.** `/api/silence/range` and
  `/api/silence/history` called SQLite directly inside their handlers, and the
  silence assessment built its history context there too. Harmless at 0.027 s
  and 0.003 s, but a wait long enough to outlast the flush, spent on the loop,
  would freeze every request for its duration. Lengthening the timeout without
  moving them would have traded lost writes for a stalled server.

`tools/check_db_lock.py` holds a write lock for six seconds and asserts that a
propagation event written under it is stored; asserts that `station_db.py`
opens SQLite only through `_connect`; and asserts that no async function in
`web_gui.py` calls a database function directly, `on_shutdown` excepted.
**Seen failing against v3.2.111 on all three**: `database is locked after
6.0 s`, 16 connect calls outside the helper, and the three on-loop reads.

### A copy is not a backup

Measuring the flush needed a copy of the live database. The first `cp` taken
while the agent was running produced a file SQLite rejected as `database disk
image is malformed`, and loaded 171,935 stations where a copy minutes earlier
had loaded 252,425. It was torn mid-write. SQLite's online backup API copied the
same live database in 0.31 s, and the result passed `integrity_check`.

No backup of this database existed anywhere on the server. One does now, on the
host rather than in the application: `/usr/local/sbin/aprs-db-backup` runs
nightly at 04:17 from `/etc/cron.d/aprs-db-backup`, uses the online backup API,
runs `integrity_check` on the copy, and keeps seven in `/var/backups/aprs-agent`.
First run: 79.8 MB, 252,440 stations, 1.04 s, integrity ok.

### Still open

The flush rewrites a quarter of a million rows every minute to persist the few
thousand that changed. That is why the lock is long. A longer wait makes the
collision survivable; it does not make it rare. Watch the journal for a week:
if `database is locked` no longer appears, stop there. If it does, the next step
is either WAL mode — which changes the file set every copy has to know about —
or a flush that writes only the stations touched since the last one.


---

## F-2026-09-19-01 — every restart reused message numbers 2 and 4, and a client showed one line of a two-line answer

**Fixed in v3.2.115.**

### What was seen

The operator asked DMWGPT *"What is my location?"* from the aprs.fi iPhone app,
logged in as `TA3HRJ-10`, and saw a single line. The gateway had sent two, and
the app had acknowledged both:

    00:18:51  TX to TA3HRJ-10  {2  "TA3HRJ-10: 38.455,27.108 (KM38nk) 12d ago via APRSFI. My own --"
    00:18:56  TX to TA3HRJ-10  {4  "feed only; full history: aprs.fi"
              TA3HRJ-10>APFII0,TCPIP*,qAC,APRSFI::DMWGPT   :ack2
              TA3HRJ-10>APFII0,TCPIP*,qAC,APRSFI::DMWGPT   :ack4

### Why

The only earlier exchange between the two was on 2026-09-06: *"Test"*, answered
in two parts. Both conversations were the first reply of their process, and the
counter started from zero at every restart:

    self._msg_counter = (self._msg_counter + 1) % 999 + 1

so the first two numbers after any restart were always **2 and 4**, whoever the
reply went to. The station received `{2` and `{4` from DMWGPT twice, thirteen
days apart. APRS clients recognise a message they have already shown by sender
and number, acknowledge the repeat and do not show it again — exactly what an
acknowledged line that never appears looks like. There were five restarts on
2026-09-17 alone.

The formula also stepped by two, halving a range that was already only 999
wide.

**Not established:** how the aprs.fi app treats the repeat in detail. Both
numbers repeated and one line still appeared, which suggests it may overwrite
the earlier message rather than drop the new one. The server side is certain;
the client's rendering was inferred.

A second client was also logged in as `TA3HRJ-10`, through `T2TURKIYE` with
tocall `APRS`, and acknowledged only the first part. It was not what the
operator was looking at, and its only packet in thirty hours was that
acknowledgement.

### What changed

- The last number used is kept in `ai_gateway_msgid` next to the config file
  and read back on start, so a restart continues where the last lifetime
  stopped.
- Without a config path, or if the file cannot be read, the counter starts from
  the clock at one number per 30 s — a 35-day cycle — so two lifetimes never
  start from the same constant.
- Numbers step by one and wrap from 99999 to 1: numeric, 1-5 characters, as
  every client already accepted.
- A file that cannot be written costs one warning and the reply still goes.

`tools/check_msg_ids.py` sends a two-part reply to the same station from two
lifetimes sharing a config path and asserts the numbers differ; does the same
without a config path an hour apart; and asserts the step, the 1-5 digit shape,
the wrap and the unwritable-file case. **Seen failing against v3.2.114 on four
of six**, reproducing `['2', '4']` before and after a restart.

### Also seen, not changed

The answer itself is one sentence by design: a first-person position question
is answered from the registry by a fixed template, not by the model
(F-2026-09-10-02). And that sentence was stale, *"12d ago"*, because the app
sends messages as `TA3HRJ-10` but no position — and still under the operator's
former callsign.

---

## F-2026-09-20-01 — the first strangers to use the gateway asked what it could do, and that was the one question it could not answer

**Fixed in v3.2.116.**

### What was seen

The gateway was announced in a Facebook APRS group on 2026-09-20. Two people
who had never used it put questions to it within twenty minutes, and both
exchanges went wrong in a way the operator could read straight off the log.

`STN115-5` opened with *"hello can you help me?"*, asked four questions about
William Shatner, and then asked the thing a newcomer always asks:

    13:46:55  STN115-5>DMWGPT  what else can you do for me?
    13:46:56  DMWGPT>STN115-5  Too many questions - please wait 3 min, then ask again
    13:51:04  STN115-5>DMWGPT  what else can you do for me?
    (nothing)

The limiter was working as built: five tokens, one back every six minutes, one
notice per episode and silence after it, so a sender who keeps asking cannot
turn a distant igate into a repeating transmitter (F-2026-09-10 era design,
kept). But the question it refused costs no model call and no money, its answer
is a fixed sentence, and it was the last thing that stranger heard from the
service.

The answer he did get earlier was no better: *"hello can you help me?"* went to
the model, which replied with a description of itself that nobody had checked.

`STN116-5`, the same afternoon:

    13:56:52  STN116-5>DMWGPT  Tell me a joke about the weather
    13:56:53  DMWGPT>STN116-5  STN117-13 28km away, 3min ago: 23.3C, 92%RH, 1013mb, gust --
    13:56:58  DMWGPT>STN116-5  0.9m/s. My own feed only, not a forecast

The weather shortcut ran before the model and matched the word `WEATHER`
anywhere in the text. Naming the weather was read as asking for it.

### Why it matters

Both faults are invisible from the inside. The service logged a successful
weather lookup and a correctly enforced rate limit; nothing was marked broken.
What they cost was the first impression of two people who had just been told
the thing was worth trying.

### What changed

- A capability question is answered by the code: *"I answer short questions
  sent as APRS messages. Also: your own station (ask where am I), nearest APRS
  weather, and TEST. No news, no other stations' positions."* Turkish gets the
  same in Turkish, folded to ASCII on the way out like any answer.
- It is answered **before** the token bucket, because it costs neither a model
  call nor a token — and **at most once per sender per ten minutes**, because a
  free answer that came every time would be a way to key someone else's
  transmitter on demand. After that it follows the ordinary rules.
- The weather shortcut now stands down when the question asks for a joke, a
  poem, a song, a story or a riddle, in either language, and the question goes
  to the model like any other.

`tools/check_gateway_intent.py` asserts that a capability question is answered
without a model call and without spending a token, that the fixed text does not
come back twice in a row, that the Turkish path answers in Turkish and in
ASCII without truncation, that a joke about the weather reaches the model, and
that a real weather question still reaches the registry. **Seen failing against
v3.2.115 on six of its assertions.**

### Also seen, not changed

`STN116-5` asked *"Propagation near me"* and *"Who is stn117"*. The first was
refused for want of live data by a program whose own map draws propagation
openings; the second was refused as a third-party lookup two minutes after the
weather answer had disclosed that same station's callsign, distance and
readings. Neither is a bug in what shipped here. Both are the same underlying
gap: the gateway does not know what its own host knows, and the refusal texts
say "I don't have the data" where the truth is "I am not allowed to".

---

## F-2026-09-20-02 — the gateway forgot the sentence before, and a station asking a third time got nothing

**Fixed in v3.2.118.**

### What was seen

`STN118-9` found the gateway on 2026-09-20 and spent half an hour on it. The
first exchange went well:

    14:15:30  STN118-9>DMWGPT  I want to travel from Bremen to Berlin. What is the best way?
    14:15:32  DMWGPT>STN118-9  No live data here. Best bet: Deutsche Bahn train, Bremen Hbf --
    14:15:37  DMWGPT>STN118-9  to Berlin Hbf, roughly 4h with ICE. Check bahn.de.

The second did not:

    14:16:39  STN118-9>DMWGPT  How long would it take by car?
    14:16:40  DMWGPT>STN118-9  I don't have route or traffic data, and you haven't told me --
    14:16:45  DMWGPT>STN118-9  the two places. Please resend with start and destination.

Every question was sent to the provider on its own: one user message, no
history. A follow-up that names nothing, which is how people actually write
them, arrived with no subject.

He then re-sent the same two messages four times over the next fifteen
minutes — which is what someone does when they are working out why a service
does not follow them — and one of those repeats was answered by nothing at
all:

    14:19:08  STN118-9>DMWGPT  I wonder what you can help me with.
    (nothing)

That was the replay cache: an answer may be replayed twice, and after that the
sender is treated as stuck rather than unlucky. The rule was written for a
shared channel (F-2026-09-19-01 built the replay in the first place), but the
cost lands on the sender as silence, which is what a dead gateway looks like.

One more, the same afternoon: *"I wonder what you can help me with."* did not
match the capability patterns added hours earlier in v3.2.117, so it went to
the model, which described the service in its own words. Two different
stations sent that same sideways phrasing.

### What changed

- **The last three exchanges with a station ride along with its next
  question**, for ten minutes, in memory only and never written to disk. Each
  turn is one short APRS message and its answer, so a call grows by a few
  hundred characters.
- **A spent replay no longer means silence.** The cached answer goes out
  again — still no second model call, so one question is still one call — and
  from that point each copy costs a rate token, so how often someone may ask
  is the bucket's decision rather than a flat cap of two.
- **The capability patterns take the sideways forms**, anchored at the end so
  "can you help me with converting miles to km" is still a question for the
  model.

`tools/check_context.py` asserts that a follow-up reaches the provider with
the exchange before it, that one station's history never reaches another's
question, that an hour-old exchange is forgotten, and that the same question
asked four times is answered four times. **Seen failing against v3.2.117 on
the first and the last.** `tools/check_gateway_intent.py` grew the two
phrasings and the counter-example; **both phrasings were seen going to the
model** before the change.

### Also seen, not changed

Two parts of earlier answers appeared on aprs.fi at 14:35, minutes after they
were sent, with no matching line in the journal and no row in the message
history. The agent neither sent nor received anything at that time. The likely
reading is an igate retrying delivery to RF and a second igate gating the
repeat back onto APRS-IS — which would also be the first direct evidence that
the replies reach RF near the sender. Settle it from the packet path: `qAR`
means it came back from RF, `TCPIP*` would mean it came from here.

---

## F-2026-09-20-03 — the same question, numbered twice, paid for twice

**Fixed in v3.2.119.**

### What was seen

`STN119-5`, on the afternoon the gateway was first announced:

    14:29  STN119-5>DMWGPT  When was Dream Police by cheap trick released
    14:30  DMWGPT>STN119-5  Cheap Trick's "Dream Police" album came out in 1979 (Sept 21 --
    14:30  DMWGPT>STN119-5  US). The title single was released in 1979 too. No live data --
    14:30  DMWGPT>STN119-5  here, but that date is well documented.
    14:30  STN119-5>DMWGPT  When was Dream Police by cheap trick released
    14:30  DMWGPT>STN119-5  Cheap Trick's "Dream Police" album was released September --
    14:30  DMWGPT>STN119-5  21, 1979; the title single followed in 1979 as well. No live --
    14:31  DMWGPT>STN119-5  data here, but that date is well documented.

One question, asked once in the plain sense of the word, answered twice a
minute apart: two provider calls, six transmissions, and two answers that
differ only in wording.

The dedup key is the sender plus the APRS message number, and a client that
gives up waiting numbers its re-send afresh. The key for a packet with no
message number has always been the sender plus the text — the case this
misses is precisely the one where the sender's own client is trying hardest.

### What changed

A second index, kept for two minutes: the sender and the question with case,
spacing and punctuation removed. A message whose words were already asked
inside that window is filed under the first question's key, so it takes the
replay path — the earlier answer goes out again, with its own message number,
and no second call is made. Past two minutes the words are a new question
again, because by then asking the same thing means asking, not retrying.

`tools/check_replay.py` gained the case: the same text sent twice with
different message numbers must cost one provider call and must still be
answered both times. **Seen failing against v3.2.118 at two calls.**

### Also seen, not changed

Both answers carried "No live data here" on a question about a 1979 record.
That was the operator's `system_prompt`, not the code, and was made
conditional in the live config the same day — no release, because the gateway
re-reads its own section every five seconds.

---

## F-2026-09-20-04 — the gateway refused what its own registry held, and gave a reason that was not the reason

**Fixed in v3.2.120.**

### What was seen

`STN120` introduced himself with a grid and asked two questions:

    16:01  STN120>DMWGPT  de Frank EM97xe
    16:04  STN120>DMWGPT  what is my distance to fairfax, va
    16:04  DMWGPT>STN120  No live position data, so I cannot calculate that. Check --
    16:04  DMWGPT>STN120  aprs.fi for your beacon and use its distance tool.
    16:09  STN120>DMWGPT  what is my nearest igate
    16:09  DMWGPT>STN120  I have no live station or igate data. aprs.fi or findu.com --
    16:09  DMWGPT>STN120  can show igates near EM97xe.

Both refusals were false in the same way. The registry held his position - the
map was drawing him while he asked - and it classifies igates by symbol and
records which gate last carried each station. The only thing genuinely missing
was a way to turn "fairfax, va" into coordinates.

`STN116-5`, earlier the same afternoon, asked *"Propagation near me"* and was
sent to hamqsl.com by the program that had measured 247 openings that week and
draws them on its own map.

Measured on the live registry: 262,429 stations, of which 21,786 are
igate- or gateway-symbolled with a position, and 75 within 250 km of the
operator's QTH. A full scan takes **79 ms**, so it belongs off the event loop
beside `nearest_wx` - and it is not a reason to refuse.

### The decision behind it

Third-party lookup had been refused since the feature was written, on the
grounds that a service answering "where is XX1YYY" is a different object from
a map somebody chose to open. Re-examined on 2026-09-20 and changed:

- The data is published to be seen, and aprs.fi serves the same beacons and
  keeps them for up to 36 months. A refusal here protects nobody.
- The asker is identified - their callsign is in the packet - which is more
  accountability than a web page asks for.
- What makes it defensible is the boundary, not the refusal: **one
  observation, never an identity**. Position, age, distance, station type.
  No name, no licence record, no address, no history summary.
- The subject gets a lever: a station that sends `NOLOOKUP` is left out of
  other people's answers, `LOOKUP` puts it back, and the refusal then says so
  rather than pretending the data is missing. Documented in `HELP.html`.

### What changed

- `station_db.nearest_of_type()` and `has_gated()`: the closest stations of a
  symbol type, and whether a callsign has actually been seen gating.
- The gateway answers **which igate gated this message** from the packet path,
  and says plainly that nobody is hearing a sender who came in over the
  internet - a `qAC` path names a core server, not an igate
  (`is_backbone_gate`, written for the same confusion).
- **Nearest igates**, from the registry, with distances.
- **Openings near you**, from the propagation links the program has just
  measured, within 400 km and three hours.
- **Another station's last position**, with its age and its distance from the
  asker.
- Refusals now name their own reason: no data, no place names, or a station
  that opted out.

`tools/check_lookup.py` holds all seven, including the opt-out surviving a
restart and an opening on the other side of the world not counting as near.
**Seen failing against v3.2.119 on fifteen assertions.**
`tools/check_selflookup.py`, which had encoded the old refusal, was rewritten
to the new boundary rather than deleted.

---

## F-2026-09-20-05 — two services talked to each other, and ours invented what it was doing

**Fixed on master, untagged at the time of writing.**

### What was seen

Caught live at 17:59 local while a read-only listener was watching DMWGPT's
own traffic for something else:

    16:59:41  DMWGPT>QRX   Stored and queued for STN121; it will go out on the next --
    16:59:46  DMWGPT>QRX   beacon. 73
    16:59:46  QRX>DMWGPT   QRX holds missed msgs. Send REG to start.
    16:59:47  DMWGPT>QRX   Understood. Nothing more to send; your message to STN121 is --
    16:59:52  DMWGPT>QRX   queued and will go out on the next beacon. 73
    16:59:53  DMWGPT>QRX   replaying answer (1 left)
    16:59:58  DMWGPT>QRX   replaying answer (0 left)
    17:00:04  DMWGPT>QRX   resending answer (replays spent)
    17:00:11  DMWGPT>QRX   resending answer (replays spent)
    17:00:17  DMWGPT>QRX   resending answer (replays spent)
    17:00:23  DMWGPT>QRX   Too many questions - please wait 5 min, then ask again

`QRX` is another APRS service: it holds messages for stations that were not
listening and re-delivers them. It sent its own advert here. Three things then
went wrong at once:

1. **The model answered a machine as if it were a person.**
2. **It invented a capability.** This gateway cannot store, queue or forward
   anything, and it told another service twice that a message to STN121 was
   queued for the next beacon. On the air, to a third party, about traffic
   that never existed.
3. **The repeat handling amplified it.** Two replays and three resends, each
   one a transmission, until the token bucket stopped the episode. Eleven
   packets in forty seconds between two automatic stations.

The replay-then-resend behaviour is new: before v3.2.118 an exhausted replay
was met with silence, which would have damped this. Silence was removed
because it cost a human their answer (F-2026-09-20-02); the cost of removing
it shows up here, and the answer is not to bring silence back but to stop
talking to machines.

### What changed

- **A sender whose callsign is not callsign-shaped is ignored, before the
  ack.** APRS service names are built that way: `QRX`, `WXBOT`, `SMSGTE`,
  `EMAIL-2` carry no digit where a callsign must. A licensed station always
  has one, and a tactical name that wants an answer can ask from a callsign.
- The live `system_prompt` now states that the gateway cannot store, queue,
  relay or forward, and must never say it will. Config only, no restart.

`tools/check_gateway_intent.py` holds both halves: a service advert draws no
packet at all, not even an ack, and a licensed callsign is still answered.
**Seen failing on three assertions**, including the ack.

### Also learned

`QRX` re-delivers messages that were missed. That is a plausible reading of
the duplicate answer parts seen on aprs.fi at 14:35, 15:35 and 17:26, each
about four minutes after the original and with nothing in our journal: a
store-and-forward service repeating what it heard, not this station sending
twice.

---

## F-2026-09-24-01 — an idle Telegram bot filled the error counter

**Fixed in v3.2.129.**

### What was seen

62 `[telegram] poll error` lines in 24 hours on the VPS: 59 read timeouts, one
connection reset, two slow TLS handshakes. No Telegram message was missed
among them. Every line reached the operator's error counter, which counts any
log line containing "error" — and `TimeoutError` is spelt with it. This was
item 9 of AUDIT-2026-09-15 and had not been done: the tag it was planned for
went to something else.

### Why

getUpdates is a long poll. Telegram was asked to hold the request for 10 s
when there was nothing to deliver, and the HTTP client was given 15 s to
receive the answer. Five seconds covers the round trip only on a good day, so
an idle bot timed out several times an hour.

### What changed

- The HTTP timeout on getUpdates is the long-poll wait plus 20 s.
- A lone failed poll is logged as a plain line naming its kind (`timeout`,
  `connection reset`, `network`) without the exception's class name. Three in
  a row is an outage and is counted as one error, however long it lasts; its
  recovery is logged and not counted. Offsets mean the next good poll delivers
  whatever the failed ones would have.

`tools/check_telegram_poll.py` feeds the loop's own output through
`web_gui`'s error classifier. **Seen failing on all four assertions**: a 5 s
margin, 4 errors counted from four isolated failures, 12 from one twelve-poll
outage, and no recovery line.

---

## F-2026-09-24-02 — the public map waited for the registry flush

**Fixed in v3.2.130.**

### What was seen

`/api/silence/range` against the public map, 30 requests two seconds apart:
29 answered in 0.2-1.0 s, one in 8.0 s. A page load in the browser saw the
same request take 9.0 s and 8.6 s, and `/api/stations` 5.4 s. The query runs
in 4 ms on the live database.

### Why

Once a minute `save_sqlite` rewrites the registry and holds the write lock for
10-18 s (F-2026-09-15-01). In rollback-journal mode a writer that spills its
cache or commits takes an EXCLUSIVE lock, and every reader queues behind it.
The v3.2.112 fix moved the waiting off the event loop and made it long enough
that nothing is dropped — 0 "database is locked" lines in the 48 hours before
this — so what was left was the delay, landing on whoever opened the map at
the wrong second. AUDIT-2026-09-15 had deferred WAL until the journal was read
again on 2026-09-23; this is that reading.

### What changed

The first writable connection through `station_db._connect` puts the database
in WAL mode, which is stored in the file. Readers now see the last committed
state without waiting for a writer.

The cost is the file set: `aprs_stations.db` is now accompanied by `-wal` and
`-shm` while the agent runs, and a plain file copy of the `.db` alone can miss
committed data. The nightly backup already uses SQLite's online backup API,
which is correct in both modes. A read-only connection still needs the
directory to be writable by someone who has opened the database, which on the
VPS is the agent itself.

`tools/check_db_wal.py`: **seen failing** with `journal_mode` `delete` and a
reader waiting 4.07 s behind a 4 s writer; after the change the reader answers
in 6 ms. It also holds that a read-only connection opens the file and that an
online backup passes integrity_check.

---

## F-2026-09-24-03 — email was switched on for two months and could not send

**Fixed in v3.2.131; the live config was corrected the same day.**

### What was seen

The SMTP extension on the VPS had `enabled = true` and
`smtp_server = "smtp.example.com:587"` — the template's value, unchanged in
every config backup back to 2026-07-17. It logged "SMTP initialized" at every
start and `/api/info` reported `smtp: true`. No message could have been sent.

Correcting the server exposed a second fault. `from_email` held
`Operator Name, TA3HRJ <operator@example.com>`, and the same string was passed to
`sendmail()` as the envelope sender. The unquoted comma makes it two
mailboxes, so the SMTP conversation would have carried
`MAIL FROM:<Operator Name, TA3HRJ <operator@example.com>>`, which no server
accepts, and the From header parsed as two senders. A display name decided
whether any mail left. The monitor's email notification in `web_gui.py` had
the same construction.

### What changed

- `sender_addresses()` in `smtp_ext.py` parses `from_email` into a From
  header and a bare envelope address; anything that is not exactly one
  address falls back to the login. The extension and the monitor
  notification both use it.
- An extension whose server, login or sender still holds a template value
  says so at start, as an error, and reports its health as error. A send
  that succeeds or fails now sets the health too.
- `/api/info` carries `health.smtp` beside `health.ai`: `off`, `idle`, `ok`
  or `error`.
- Live config, no release needed: server `smtp.gmail.com:587`, and the name
  quoted as `"Operator Name, TA3HX" <operator@example.com>`.

`tools/check_smtp_sender.py` sends through the real code path into a fake
server. **Seen failing on four of five assertions**: the broken name reached
the envelope as it stood, a well-formed one did too (smtplib would have
normalised that one on the wire, but it was luck), the monitor branch used the
raw string, and placeholder values drew no remark.

---

## F-2026-09-24-04 — a reading from 146 km away looked like the local weather

**Fixed in v3.2.132.**

### What was seen

STN122 asked for the weather at Arisaig on 2026-09-20 and was answered from
a station 146 km away, inside the configured 250 km radius. The answer was
in the same shape as one from down the road:

    MM0ABC-13 146km from you, 15min ago: 11.4C, 88%RH, 1012mb, ...

The distance was in it, behind the callsign, and nothing said this was not
his weather. The origin wording from v3.2.121 ("from you", "from IO76") told
him where it was measured from; it did not tell him the reading was too far
off to be his.

### What changed

Past 30 km (`_WX_LOCAL_KM`) the answer leads with the distance and says so:

    Nearest APRS weather is 146km from you, not local: MM0ABC-13 15min ago: ...

A reading within 30 km keeps the old shape. The radius still decides whether
there is an answer at all; this decides how a distant one is presented. The
template and the README say the same.

`tools/check_weather.py` has two new cases: a 146 km reading inside a 250 km
radius must put the distance before the station's callsign and say "not
local", and a 12 km reading must not. **Seen failing on both assertions** for
the far case.

---

## F-2026-09-24-05 — sixteen empty catches in the page could hide a fault of its own

**Fixed in v3.2.133.**

### What was seen

v3.2.122 shipped `T[lang]` in a page whose translation table is `S`. v3.2.123
moved the line into `fillGateway()` inside `try{...}catch(e){}`, which kept
the rest of the page alive and hid the cause: the counter did not appear, and
nothing anywhere said why. Found in v3.2.124 by reading the code, not from
any report.

A sweep of `static/index.html` found 32 empty catch handlers. Sixteen wrap a
single browser API — `localStorage`, `sessionStorage`, the clipboard, the
service worker, `abort()` — where nothing of ours can fail, and are right as
they are. **The other sixteen wrapped the page's own code together with a
request**, so a bug and a dropped connection ended the same way:

| where | what a fault there would have done, silently |
|---|---|
| the 5 s station poll | `renderMap()`, `renderStations()`, `renderProp()`: the map stops updating |
| the silence poll | the alert panel and the missing-station list freeze |
| the timeline | scrubbing shows nothing, the scale does not draw |
| the Messages tab | the tab stays empty |
| `fillGateway()`, About, init | the v3.2.122 case, and the header, version and module badges |
| module status, station detail | stale badges, the slim record in place of the full one |

None of these is known to be failing now. The finding is that if one did,
the page could not say so.

### What changed

A failed request is weather — the next poll asks again — so it stays quiet.
A failed render is a bug. `api()` and the two raw `fetch` calls of the
station polls now mark their own failures (`netFail`, `net()`), both the
request and the JSON parse, so a 502 page that is not JSON counts as the
network too. `quiet(e)` returns silently for those and for nothing else:
anything unmarked goes to `console.error`, and on the admin page to
`/api/clientlog`, once per distinct message per page load, so a fault in the
5 s poll is one journal line and not seventeen thousand a day. The public
app has no `clientlog` route (by design, see `post_clientlog`), so there it
reaches the console only.

The four handlers that already said something (`save_err`, `stop_failed`,
the start button, `Failed to load config`) keep their message and now also
hand the error to `quiet`, because "save failed" was also what a bug in
`getCfg()` would have printed.

### Measured in a browser against a local server

| injected | console | server journal |
|---|---|---|
| `renderSilence` throws `ReferenceError`, polled twice | 2 lines | **1 line**: `[clientlog] ui-error \| ReferenceError=T is not defined -> at=...` |
| `about-gw-link` removed, `fillGateway()` called | 1 line | `TypeError=Cannot set properties of null (setting 'hidden') -> at=at fillGateway (/:2902:19)` |
| every `fetch` rejected; silence poll, timeline, About | nothing | nothing |
| every `fetch` answers a 502 HTML page | nothing | nothing |
| public app, the same `ReferenceError` | 1 line | no request made |

A clean load of both apps printed no console error.

`tools/check_silent_catch.py` finds every `try{...}catch(x){}` with an empty
handler and fails if its try block calls a function the page declares or
parses a response; it also requires `quiet` to pass only `.net` errors, `api()`
to mark both the request and the parse, and `fillGateway` to hand its error to
`quiet`. **Seen failing** against v3.2.132 with 21 problems — the sixteen
handlers above and the five missing pieces — and with 2 when only
`fillGateway`'s handler was put back. Promise-style `.catch(function(){})`
is not covered: the three in the page are deliberate.

---

## F-2026-09-25-01 — the silence AI timeout could not be set from a measurement, because nothing measured it

**Instrumented in v3.2.134. The timeout itself is unchanged, at 20 s.**

### What was seen

AUDIT-2026-09-15 item 10 counted twelve silence assessments hitting the 20 s
read timeout in 24 hours and said to measure the provider's latency for a
week before choosing a number. The journal could not supply that week. Only
failures reached it; the notes that arrived left no trace of how long they
took.

What the journal did hold, read on 2026-09-25 across its whole history
(from 2026-08-21):

| | |
|---|---|
| silence alerts logged, 2026-09-10 to 09-24 | 110-361 a day |
| AI assessment failures, whole history | **28** |
| of them, 2026-09-14 between 20:32 and 23:24 | **27**, all "The read operation timed out" |
| the rest | 1, an HTTP 503 on 2026-09-18 |

So the twelve the audit counted were the tail of a three-hour window on one
evening, and on every other day of the record the failure count is zero or
one. That points at a provider incident (the provider is DeepSeek), not at a
limit set too tight for ordinary answers — but that is an inference from
failures alone. Whether ordinary answers take 2 s or 18 s is exactly what was
not recorded, and it decides whether 20 s has any margin.

**A correction to the audit.** It said the call "already runs in the
background, so a longer timeout costs nothing but a later note". The provider
call runs in an executor, so the event loop is free, but the silence monitor
awaits each assessment in turn before it sends that alert and moves to the
next. During the 2026-09-14 window every new alert cell held the pass for
20 s. A 60 s timeout would have held it for 60. A longer timeout costs the
next alert's notification as well as this alert's note.

### What changed

`_silence_note()` wraps the assessment and logs how long it took, whichever
way it ends:

    [silence] AI note for KM38 in 3.4 s
    [silence] AI note for KM38 in 2.1 s, empty
    [silence] AI assessment failed after 20.0 s: The read operation timed out

The duration covers the whole assessment as the loop sees it, including the
history read, which under WAL takes milliseconds. The success lines match none
of the patterns `_count_log_lines` counts as errors; the failure line still
does, as before. Roughly 130 extra journal lines a day.

`tools/check_ai_note_latency.py` drives `_silence_note` with a stand-in
provider: a note, a timeout and an empty answer must each produce one line
with a duration, no success line may read as an error, and `_assess_silence`
may be called from nowhere but `_silence_note`. **Seen failing** against
v3.2.133 on both counts: no `_silence_note`, and `_assess_silence` called
directly from `_silence_watch_loop`.

### What to do with it

Read it after 2026-10-02:

    journalctl -u aprs-agent --since 2026-09-25 -o cat \
      | grep -oP 'AI note for \S+ in \K[0-9.]+' | sort -n \
      | awk '{a[NR]=$1} END {print NR, "p50", a[int(NR*.5)], "p90", a[int(NR*.9)], "p99", a[int(NR*.99)], "max", a[NR]}'

If p99 sits well under 20 s, the limit is not the problem and the answer to
item 10 is to leave it. Only if ordinary answers crowd the limit is there a
number to choose — and then with the cost above in view. `_call_ai_api` also
serves station AI and propagation notes, so a change there moves all three.

---

## F-2026-09-27-01 — a bot loop elsewhere on the feed erased the gateway's own conversation

**Fixed in v3.2.135.**

### What was seen

Asked on 2026-09-27 to review DMWGPT's traffic, `message_history` held 11
gateway rows for the past seven days, while `gateway_users` said STN030
(09-22), STN123 (09-23) and STN124 (09-24) had asked questions in that time,
and STN125 more than the one question left. The table's oldest row of any
kind was from 2026-09-24 20:20. Fourteen days of the service's own record had
become about two.

### Why

`message_history` keeps the gateway's conversation and anything matching the
station filter (F-2026-09-01, v3.2.101), under a fourteen-day age limit and a
hard cap of 20,000 rows. The cap was written to bound the station-filter
traffic and counted every channel.

On 2026-09-25 from 01:55:17 to 03:30:51 UTC — 96 minutes, about 64 a
minute — two automatic stations answered each other 6,102 times: STN126, an
auto-responder ("Mesajiniz alindi. Tesekkur ediyoruz - DARD81"), and
STN127-15, a menu bot ("Or choose: 1-QSL 2-Board 3-WhatsApp"). STN127-15
read every text as a menu command and answered with four numbered messages
(4,884 in all); STN126 answered each with a free-text receipt or "HATA:
Mukerrer Mesaj!" (1,218). A receipt sent as a message rather than as an APRS
`ack` is what kept it going. STN126 matches `YM*` in the station filter, so every message
was kept — 9,709 station-filter rows that day against the ~840 a day the
design was measured at. The cap then took the oldest rows, and the oldest
rows were DMWGPT's. The loop stopped by itself; nothing of ours was party
to it. Same shape as the QRX exchange of F-2026-09-20-05, one step removed.

### What changed

The cap applies to channel `APRS` only — the station-filter traffic it was
written for. The AI gateway and the bridges (Telegram, WhatsApp, Email,
Twitter, Bluesky) are the service's own conversations, a few dozen rows a
day, and are bounded by the age limit alone. The table is still bounded:
20,000 rows of station-filter traffic plus fourteen days of its own.

`tools/check_message_history.py` case 9 stores five gateway and three
Telegram rows a day old, then 20,500 newer rows from a looping pair: all
eight must survive and the station-filter rows must stay at the cap. **Seen
failing** against v3.2.134: "5 of 5 gateway messages evicted by 20500 newer
rows of other traffic".

### Not recovered

The evicted rows are not restored by the fix. The journal still carries the
`[ai-gateway] RX` / `TX` lines for them (without message numbers), so they
could be written back; that is a write to the live database and was left for
the operator to decide.

> **Correction, 2026-09-27 (same day).** The loop was not the start of it.
> Every nightly backup from 09-21 to 09-24 already held exactly 20,000 rows
> with the oldest about seven days back (09-17 in all four), so the cap had
> been evicting everything past a week — the gateway's conversation included —
> since well before the loop. "Fourteen days" was never true of this table;
> the loop took it from seven to two. And the better source is not the
> journal: the 2026-09-24 backup holds all 266 gateway rows from 09-19 00:18
> (the first gateway traffic on record) to 09-23 23:36 with their message
> numbers, a strict superset of the 189 journal lines for the same span —
> the journal logs at receipt, the table a minute later, and it lacks the
> limiter's replies. There was no gateway traffic between 09-23 23:36 and the
> live table's oldest row, 09-24 20:01, so the backup closes the gap.

### Also seen in the same review, not changed

- The "nearest igates" answer to STN125 was 72 characters and went out as two
  packets, the second carrying only "feed only." — the fixed tail
  ". My own feed only." pushed it past 64. A second packet on the air for
  two words; any change to the tail is wording and gets a draft first.
  **Changed in v3.2.136, at the operator's word on the draft:** when the
  short form keeps the answer in one packet, the tail is " (own feed)";
  otherwise the sentence stays. The one-igate answer had the same spill
  (`…18km (seen gating). My own --` / `feed only.`) and is one packet now.
  `tools/check_lookup.py` case 8 reproduces STN125's two igates and fails
  against v3.2.135 ("went out as 2"); case 9 keeps the full sentence on a
  listing too long for one packet either way.
- "SAAT VE TARIH?" was answered by the model with "Yerel saat dilimini
  bilemem", although the sender's position puts him in Turkey, and a stray
  "Yoksa" opened the second part. Time and date go to the model every time;
  a code path would make them exact.
  **Changed in v3.2.137, at the operator's word on the draft:** a message
  that is only a date/time question — "DATE?", "saat kaç", "SAAT VE
  TARİH?", "what day is it" — is answered from the clock in one packet:
  `2026-09-27 Pazar, 16:48 UTC (TR 19:48). 73`. Turkish time is added only
  for a sender whose own beacon is in Turkey (or, with no beacon, a Turkish
  callsign); anywhere else it is UTC alone, because Turkey's fixed UTC+3 is
  the only zone the code can state without guessing. After 21:00 UTC the
  Turkish part carries its own date, which the draft had missed:
  `… 22:30 UTC (TR 28.09 Pazartesi 01:30)`. Matched on the whole message
  after folding to ASCII, so "what time is sunset in Izmir" and "tarihte
  bugün ne oldu" still reach the model. `tools/check_time_answer.py`: five
  cases, 14 problems against v3.2.136.

---

## F-2026-09-28-01 — the first part of an answer was lost on the way to a radio, and nothing sent it again

**Fixed in v3.2.138.**

### What was seen

2026-09-27 23:02:25 CEST, TA3HX-7 (AnyTone AT-D890UV) sent `TEST` over RF,
gated by TA3HX-10 (YAAC). DMWGPT answered in two parts, 59898 and 59899.
The radio showed only the second, and acked only the second
(`ack59899`, 23:02:34). The first part had left under a second after the
question arrived; the second went five seconds later.

Two things made the loss permanent. The gateway sent every part exactly
once. And incoming acks were dropped unread — `handle()` returned on any
message starting with `ack` or `rej` — so nothing in the program could tell
a delivered part from a lost one. APRS messaging everywhere else, the
AnyTone and YAAC included, resends a numbered message until it is acked.

Nothing in the record says a delay before the first part was ever tried;
the nearest is the DMR bridge note (outside the repo), where a reply
collided with a message the hotspot was still delivering.

Reading the send loops for this found a second fault. The two paths that
replay a cached answer slept after a part rather than before the next, so
parts one and two of a replay went out back to back. Measured with the
check below against v3.2.137: 0.00 s between them.

### What changed

Every answer now leaves through one helper, `_send_parts()`:

- **3 s before the first part** when the question came from RF (`qAR`,
  `qAO`); none for a sender typed online. The gateway's ack of the
  question itself still goes at once — if it is lost, the sender asks
  again and the dedup cache replays.
- **5 s between parts**, in every path including the replays.
- **Resend until acked.** Each numbered part is resent, same number and
  text, 40, 60 and 120 s apart — at most three times, 3 min 40 s in all —
  and stops on an `ack`, a `rej` or the REPLY-ACK form `ackNN}`. The first
  gap is 40 s, not the 30 s drafted: APRS-IS drops a packet identical to one
  it passed in the last 30 s, so a resend at 30 s would likely never reach
  the air.
- Acks and rejs are logged now (`ack from X for N`), and so is each resend
  and a part that ran out of resends.

Cost, stated: a part that is acked costs nothing more. A lost part costs up
to three more packets. A station that never acks — APRSSwift until its fix
ships — gets every part four times. Machines are still not answered at all,
so this opens no new loop with a bot. The guard rail now takes about five
minutes, because checks that ask over RF wait the real 3 s.

`tools/check_resend.py`, delays shortened: RF waits the turnaround and
internet does not; parts are spaced in answers and replays; an unacked part
goes four times and an acked one once; ack, rej and REPLY-ACK each stop the
resends; a stray ack costs nothing. **Seen failing** against v3.2.137 with
3 problems — no turnaround, one send of the unacked part, and replayed
parts 0.00 s apart.

**Correction, 2026-09-29 (F-2026-09-29-01):** "a sender heard on RF (`qAR`,
`qAO`)" was too narrow. A digipeated sender stamped `qAS` is on RF too and
now gets the turnaround.

---

## F-2026-09-29-01 — a radio heard through a digipeater was told "via APRS-IS"

2026-09-29 05:13 CEST. STN128-6 in Chile sent `TEST`:

    STN128-6>APAT81,STN129-5*,WIDE1*,WIDE2-1,qAS,STN130-1::DMWGPT   :TEST

`APAT81` is an AnyTone. The packet was digipeated by STN129-5 and entered
APRS-IS at STN130-1 - it was on RF. The answer said *"Test OK STN128-6, via
APRS-IS"*, because `_test_answer` read `qAS` as a direct login
(F-2026-08-28-02). The same reading kept it off the RF list in `handle()`,
so the first part left with no turnaround.

Neither part was acked. 59900 and 59901 were each resent three times
(05:13:55 to 05:17:00) and logged *"no ack ... after 3 resends"*, as
designed. The station does ack: it sent `ack3` to STN128 at 00:49 the same
night. The likeliest reading - inference, not measured - is that no igate
there transmitted our reply to RF, which is outside our control.

### What changed (v3.2.139)

A used digipeater hop before the q-construct (`*`, not `TCPIP*`/`TCPXX*`)
now counts as RF whatever the q-construct is:

- `_test_answer`: a `qAS` packet with such a hop answers *"heard on RF,
  into APRS-IS at STN130-1"*. Not "gated by": the name after `qAS` is
  whoever handed the packet in and can be a server (the F-2026-08-14-41
  mistake). `qAS` with no hop, and anything with `TCPIP*`, stay *"via
  APRS-IS"*; `qAR`/`qAO` answers are unchanged.
- `handle()`: `_digi_hop(path)` adds such a sender to the RF set, so the
  first part waits the 3 s turnaround.

Cost: those senders' first part leaves 3 s later; the answer grows by the
longer phrase and still fits two parts.

`check_signal_report` gained three cases (the Chile packet, `qAS` with
`TCPIP*`, `qAS` with no hops) and `check_resend` one (a digipeated `qAS`
sender waits the turnaround). **Seen failing** against v3.2.138: the Chile
packet answered *"via APRS-IS"*, and its first part left after 0.00 s.

---

## F-2026-10-04-01 — the kept Messages view showed two days as one, with no dates

The operator sent a screenshot of the Messages tab, "Kept (14 days)" view,
and pointed out it carried no date. The rows were from two days - STN131-8
on 2 October 19:40-19:48 CEST and STN132-5 on 3 October 23:33 - shown as
bare clock times, newest first, so the older conversation looked like the
later part of the same evening. The dates came only from the journal.

`fmtClock()` was `toLocaleTimeString` and nothing else. The same function
drew "last seen" in the off-the-air list, and the station detail's "first
seen" - often weeks old - had its own copy of the same call.

### What changed (v3.2.141)

`fmtClock()` returns the time alone for today, and the date before it
otherwise (`02.10 20:44:27` in a Turkish browser, the browser's own date
order elsewhere), with the year when it is not this year. "First seen" goes
through it. `tools/check_timestamp_date.py`: `toLocaleTimeString` only in
`fmtClock`, which must show a date and compare with today, and the three
stamps must use it. **Seen failing** against v3.2.140 with 4 problems.

## F-2026-10-04-02 — a place name or a US ZIP code is answered from the sender's position, silently

Same screenshot. STN131-8 asked "weather for flemington, nj please" and was
answered `STN133 22km from you` - the station nearest the sender's last
position (`wx lookup: STN131-8 -> STN133 at 22km`), not Flemington.
STN132-5 asked "Weather around 21921", a US ZIP code, and got the same kind
of answer.

The design is right and old: no geocoding, a place name is refused rather
than guessed (`_wx_lookup` docstring; F-2026-09-20-04, "no place names"). The hole
is the detection. `_POSTCODE_IN_TEXT` matches only the UK shape (`AB1 2CD`),
so a town name or a five-digit ZIP falls through to the sender's own
position and the answer does not say it ignored what was asked. "From you"
is literally true and still not the answer to the question.

Not fixed yet. The fix belongs in the refusal, not in geocoding: say
"measured from your last position - I cannot read place names" when the
question names a place (`for X`, `in X`, `around NNNNN`) and gives no grid.
Where STN131-8 actually was is not known; the raw packet log had rotated.

**Fixed 2026-10-05, v3.2.144.** `_names_place()` recognises a place the
gateway cannot read - a word after for/in/at/near/around/of (minus
me/my/here/today/celsius and the like), a capitalised word after "to", a
five-digit ZIP, a Turkish locative (`Izmir'de`). When the answer is measured
from the sender's own position and the question named such a place, "from
you" becomes "from you (I can't read place names)", in the weather and the
igate answers alike. No geocoding was added. `check_weather` gained eight
cases (four places, four plain questions), `check_lookup` one (case 10);
**seen failing** against v3.2.143 with 4 and 1. A first version of the new
weather cases bound the output list by closure and collected the previous
case's resends; the check binds it per instance now.

---

## F-2026-10-05-01 — the silence AI timeout stays at 20 s: answers take 1 s, and the failures are outages

The read F-2026-09-25-01 asked for, taken 2026-10-05 06:45 CEST over the
journal since 2026-09-25 (v3.2.134's duration lines):

| | |
|---|---|
| notes that arrived | **1,071** (80-126 a day) |
| duration p50 / p90 / p99 / max | **1.1 / 1.4 / 1.9 / 3.1 s** |
| notes over 10 s | **0** |
| empty notes | 0 |
| failures | **12**, all on 2026-10-01: 11 silence notes at 20.4-20.7 s and one propagation note, all "The read operation timed out" |

The failures are one window, not a tail. At 21:16:56 a note arrived in
1.3 s; from 21:32:21 to 23:06:48 every call timed out - no success in
between; at 23:32:03 the next arrived in 2.2 s and the rest of the night ran
at 0.8-1.1 s. That is the shape of 2026-09-14 again (27 timeouts in three
hours, nothing either side): the provider stopped answering for about an
hour and a half and then answered normally.

**Answer to AUDIT-2026-09-15 item 10: leave it at 20 s.** The slowest
answer in a week was 3.1 s, so the limit has six times the margin over the
worst case and ten times over p99. A longer limit would not have saved one
of the twelve - in an outage nothing comes back - and would have held the
silence pass longer on each of them, delaying the next alert's notification
(the cost F-2026-09-25-01 corrected the audit on). Each timeout already
holds the pass 20 s; eleven of them on 2026-10-01 cost about four minutes
of notification delay across an hour and a half, which is tolerable.

If outages ever matter more than that, the lever is not the timeout but a
short circuit: after two consecutive timeouts, skip the note for a few
minutes and send the alert bare. Not built; nothing yet says it is needed.

## F-2026-10-05-02 — a week sharing the VPS: the agent held steady, and the one OOM kill was maintenance

The watch HANDOFF set on 2026-09-28, when the VPS began hosting a public web
SDR beside the agent (memory-capped at 2 GB), read on 2026-10-05.

**The agent.** The daily `[health] rss` line, by uptime:

| run | at 24 h | at 48 h | at 72 h |
|---|---|---|---|
| started 2026-09-28 00:04 (v3.2.138) | 1,342 MB | - | - |
| started 2026-09-29 20:03 (v3.2.139) | 1,209 MB | 1,181 MB | 1,226 MB |

Flat after the first day; no growth across three days. Six restarts in the
week, every one a `Deploy OK` (v3.2.138 to v3.2.145), none from a crash or
the kernel. 1.43 GB resident at the read.

**The neighbour.** 140 MB of its 2 GB cap at the read, no restart since
2026-09-28 07:01, nothing about memory in its log (its only errors are
"too many clients").

**The host.** 5.7 GB of 7.9 GB available; load 0.97 / 0.71 / 0.54 on 4
CPUs at the read (baseline 0.5-0.7). No load history is kept on the host,
so this is two samples a week apart, not a series.

**One out-of-memory kill, and it was not the agent's doing.** 2026-09-28
01:49:13 the kernel ran a global OOM and killed a root `git` process at
6.1 GB resident, from an interactive root session: repository housekeeping
on the host that night, outside the agent - most likely one of the
maintenance commands run in that session; it was not recorded at the time.
The agent (the same PID before and after) and the neighbour were untouched.
But a global OOM kills the largest process, and the next largest was the
agent at about 1.3 GB.

**What to do with it:** nothing for the agent. For the host: heavy
maintenance (git gc and the like) runs memory-capped -
`systemd-run --scope -p MemoryMax=2G nice -n19 ionice -c3 <command>` -
so it is killed alone rather than taking the box to a global OOM. Recorded
outside the repo too, with the host details.

---

## F-2026-10-05-03 — almost every "regional silence" alert is stations that went quiet hours apart

Asked after the alert rows became links (v3.2.147): the AI notes on the
live alerts nearly all said the stations "went down at widely separated
times". Measured on 2026-10-05.

### Now: the 12 live alerts, from each silent station's last packet

`last_seen` of every silent call, from `/api/stations/{call}`; spread =
newest minus oldest last packet in the cell.

| cell | silent / active | spread of last packets |
|---|---|---|
| OM99 | 11 / 23 | 19.1 h |
| GH70 | 6 / 6 | 17.5 h |
| OK12 | 7 / 13 | 16.8 h |
| FF55 | 4 / 14 | 14.5 h |
| ON70 | 3 / 4 | 14.1 h |
| JN27 | 6 / 13 | 9.9 h |
| FF91 | 7 / 12 | 9.8 h |
| JM76 | 4 / 8 | 9.8 h |
| FF97 | 5 / 9 | 8.2 h |
| GF25 | 6 / 9 | 6.2 h |
| RE66 | 8 / 15 | 3.1 h |
| EJ88 | 3 / 12 | 1.9 h |

**12 of 12 spread over 1.9 h or more; 10 of 12 over 6 h.** Every one is
labelled "Regional silence (possible outage)" in red.

### Fourteen days: through the AI notes

`silence_history` keeps only alerting snapshots and no per-station onset,
so the spread cannot be rebuilt from it - an attempt to infer onsets from
the first snapshot a call appears in gave 0.0 h for all 1,855 episodes,
which is the recording, not the radio. But since v3.2.12 (F-2026-08-12-01) the note is
written from a measured spread (`_onset_context`: under 2 min
"simultaneous", under 30 min "close together", else "far apart - these
stations did NOT go down together"). Classifying the 1,530 distinct alert
episodes that carry a note, 2026-09-21 to 2026-10-05:

| what the note says | episodes |
|---|---|
| far apart / independent / gradual | **1,512 (98.8 %)** |
| simultaneous or within minutes | 7 (KO19, LN05 x2, NL42 x2, and two "span 12+ h" false matches) |
| neither | 11 |

So roughly **five** episodes in two weeks look like stations failing
together; about 1,500 were announced as possible outages.

### Why

`silence_cells()` calls a station silent when it was heard inside the last
**24 h** and its gap now exceeds 3x its own beacon interval; a cell alerts
when at least 3 such stations make half of its active ones. When they went
quiet is never asked. Over a day, stations in any busy cell drop out one by
one for their own reasons - a mobile parked, a phone app closed, a
hotspot rebooted - and the 24 h window keeps each of them "silent" until
enough have accumulated. That reads as a regional outage and is not one.

### What it implies (not decided)

The signature of a real outage is the opposite: last packets close
together. A gate on the spread - alert only when the silent stations'
last packets fall within about one beacon interval of each other, else
demote to the grey "measured, not announced" like a chronic cell - would
take the alert list from ~130 a day to a handful a week, with the
notifications and AI calls that go with them.

One caution for whoever builds it: `_onset_context` measures from
`last_seen + threshold`, and the threshold is 3x each station's own
interval, so stations with different cadences show a spread even when they
stopped together. The gate should measure `last_seen` and allow for the
longest interval among them, as the table above does.

**Correction, same day (2026-10-05).** The measurement above stands; the
reading of it does not. A wide spread of last packets is *not* evidence that
the stations failed independently. The operator pointed out what this
project had reasoned through before (not found in the written record, which
is why it was missed here): one mains failure silences stations at
different times when some run on a UPS, a battery or solar - the
unprotected ones stop at once, the protected ones as their reserve runs
out, minutes to hours later, and a solar site at dusk. F-2026-08-13-14
already recorded that a staggered onset can be one moving cause (a storm
front). The proposed gate - alert only when the last packets fall within
about one interval - would have demoted exactly the long, serious outages.
**Withdrawn.** The "far apart" line `_onset_context` feeds the AI note
carries the same error: it tells the model the stations "did NOT go down
together", which is true, and invites "so no single outage", which is not.

Two further measurements, taken to separate a backed-up outage from
independent drop-outs, on the live alerts at 09:27 CEST:

| | |
|---|---|
| episodes running 2 h or more | 11 |
| ... with stations that came back during the episode | 8 (1-4 each) |
| ... with none back | 2 (DN19, EJ88) |
| opening cluster - stations within one interval of the first to fall silent | 1 in 8 of 12 alerts, 2-3 in FG40, KM59, DM15, OM99, JN27 |

Neither decides it alone. A return argues for churn, but power restored or
a solar site at sunrise also returns. A lone first drop argues against a
mains cut, which should take every unprotected station at once, but a cell
whose stations are all protected would show the same. What they can do is
be stated as facts, beside the spread, so a reader weighs them rather than
a rule deciding for them.

**Done 2026-10-05, v3.2.148.** No gate. `StationDB.onset_facts()` measures
the spread and the opening from last packets; the watch loop keeps every
station seen silent during an episode, so `/api/silence` carries
`onset: {n, spread_s, opening, window_s, returned}` on alerting cells. The
popup states them ("Stopped over 6.1 h; 1 of 4 within 40 min of the first
- 3 back during this alert") and, past 30 min of spread, that a spread does
not rule out one outage because UPS-, battery- and solar-backed stations
stop later. `_onset_context` gives the model the same three facts with what
each can and cannot show, and no longer says a wide spread argues against
one outage. `tools/check_onset_facts.py`, seen failing (9) against v3.2.147.

---

## F-2026-10-05-04 — two outside readings of v3.2.147 bundles repeated the spread error, and one invented a gate failure

The operator ran the silence evidence bundles of KM59 and LM09 (v3.2.147,
"Copy as AI prompt") through ChatGPT and Gemini and shared the four
readings for checking. Each reading answered the three questions; what they
show about the bundle:

**Right, and the bundle earned it.** All four used `recurrence` and
`novel_stations` well. KM59: STN134 (0.793) and STN135 (0.772) are this
cell's habitual missing, STN136-10 (0.03) the one new face that kept the
alert. LM09: no novel station, and both noticed `threshold_met: true` with
`alert: false` - the novelty rule demoting it, read correctly. All four
discounted the quakes (460-490 km, 7.5-19 h before) as candidates, not
causes, as the caveat asks.

**Wrong, and the bundle invited it.**

- Both read KM59's 8.9 h spread of onsets as evidence against one outage
  (ChatGPT "moderate-strong", Gemini "rather than staggering over a 9-hour
  period"). The bundle carried neither the onset facts of v3.2.148 nor the
  caveat that UPS-, battery- and solar-backed stations stop later after one
  mains failure (F-2026-10-05-03, corrected) - those went to the popup and
  our own note only.
- Both took each station's `since` as the moment it went quiet ("STN134 went
  silent at epoch 1791150220"). `since` is last packet + 3x the station's
  own interval: the threshold crossing, which shifts stations of different
  cadence by different amounts.
- Gemini blamed KM59 on STN136-10 failing as STN135's gate. ChatGPT, on the
  same bundle, pointed out that STN135 had stopped about 7 h before STN136-10.
  The bundle gave `gate_of` but not whether a gate fell silent before its
  station, and the gap was filled with a story.

### What changed (v3.2.149)

- The bundle carries `cell.onset` (spread, opening, returned), a
  `since_means` field, and a first caveat: timing does not decide the cause;
  a wide spread does not show independence; a return fits drop-outs but
  also restored power or sunrise on a solar site.
- Each silent station carries `gate`, `gate_last_seen` and
  `gate_stopped_first` - true only when the gate's last packet is older
  than the station's, null when the gate is not in the registry. On a
  KM59-shaped fixture: STN135 -> STN136-10, `gate_stopped_first: false`.
- The opening window is the first station's own interval (min 15 min), not
  the longest in the cell; on the live alerts one 4-6 h beacon had
  stretched it to hours in DM15, FJ09 and JN27.

`check_onset_facts` gained cases 5-7, **seen failing** (4) against v3.2.148.

**Open, for the operator:** KM59 alerted on one novel station among three,
with two habitual ones making up the count. Whether a single novel station
should carry an alert is a detection question, not a wording one, and is
not touched here.

---

## F-2026-10-05-05 — nearly half of the alerts in established cells open on a single new station, and many re-open within hours

Asked after F-2026-10-05-04, where KM59 alerted on one novel station
(STN136-10) among three. Measured on the 2026-10-05 04:17 backup:
`silence_history` 2026-09-21 to 2026-10-05, replaying the alert decision at
every stored snapshot with only the history before it - a cell with 12 or
more earlier threshold snapshots is chronic unless a silent station's share
of those is under 0.35 (`_NOVEL_RECURRENCE`, `_RECUR_MIN_ALERTS`). An onset
is a snapshot that alerts after one that did not, or after a gap.

| alert onsets, 14 days | 1,743 (about 125 a day) |
|---|---|
| in young cells (fewer than 12 earlier snapshots: no novelty test at all) | 695 (40 %) |
| in established cells | 1,048 |
| ... opened by exactly one novel station | **483 (46 % of established)** |
| ... by two or more | 565 |

Every single-novel onset had at least three silent stations (median 4):
one new face and the rest the cell's habitual missing. Short-lived across
the board - median three snapshots (about half an hour); 216 of the 483
single-novel onsets lasted two snapshots or fewer, as did 229 of 565 with
two or more novel and 328 of 695 in young cells.

**KM59 shows the mechanism.** On 2026-10-03 it crossed the threshold at
04:58, 09:08, 12:31, 14:55 and 19:30 with the same habitual STN134,
STN134-4 and STN135, plus one novel station that changed (STN137, then
STN136-10). Between those the cell fell below the threshold - one marginal
station beaconed - so each crossing was a new episode, a new alert and a
new notification. A cell whose habitual three are permanently silent needs
only one more station to dip briefly to alert again.

**What the replay cannot see:** `few_sites` and `no_local_path` also demote
a cell, and neither is stored, so these are upper bounds on what was
actually announced.

**What it suggests, not decided.** Three separate levers:

1. **Re-alert flicker** - require the alert to hold for two consecutive
   snapshots, or hold an episode open across a short dip. Costs about ten
   minutes of delay on a real event.
2. **One novel station** - require two novel, or a novel share of the
   silent set. Cuts close to half of the established-cell alerts, but in
   a mains failure the first to fall is the unprotected station, which may
   be the one new face, and the second may follow only hours later
   (F-2026-10-05-03, corrected). This one delays exactly the case it should
   not.
3. **Young cells** - 40 % of onsets never meet the novelty test because the
   cell has too little history. Lowering `_RECUR_MIN_ALERTS` makes
   recurrence noisier; leaving it lets every new cell alert freely.

**Lever 1 measured, same day.** The same replay, with consecutive meaning the
next scan run (1,630 runs in 14.0 days, median 12 min apart) rather than a
time gap, gives a baseline of 1,777 onsets, 127 a day; the live journal had
134 `[silence] ALERT` lines on 2026-10-04, so the replay is the right size.

| variant | onsets / day | fewer | cost |
|---|---|---|---|
| baseline | 127 | - | - |
| A: alert only if it holds for two consecutive runs | 86 | 32 % | every alert ~12 min later; 576 one-run alerts never sent |
| B: a re-crossing within 1 h continues the episode | 113 | 11 % | a new event within the hour in the same cell is not re-announced |
| B within 2 h | 101 | 20 % | same, 2 h |
| B within 3 h | 92 | 28 % | same, 3 h |
| A + B 1 h | 79 | 38 % | both |
| A + B 2 h | 73 | 42 % | both |

What A drops is an alert that met the rule for one scan and not the next:
some station beaconed within about twelve minutes. A mains failure does not
end that fast, so A's loss is small; its price is the delay. B drops nothing
but repetition. The AI side moves less than the counts: on 2026-10-04 there
were 96 note calls and 49 cached reuses, because `_AI_NOTE_COOLDOWN_S`
(3 h) already reuses a note on re-alert. Telegram goes out as an hourly
digest (`silence_digest_mins = 60`), so the operator sees the count inside
fewer messages, not fewer messages.

**Lever 1 applied, v3.2.150 (A + B 1 h).** `AgentManager._silence_episodes()`
decides openings and closings: a cell must meet the alert rule on every scan
for `_SILENCE_CONFIRM_S` = 600 s before its episode opens, dated from the
first crossing; an open episode survives a dip for `_SILENCE_HOLD_S` =
3600 s. The watch loop scans every 5 min, so "two consecutive runs" of the
replay (snapshots about 12 min apart) is written as a time, 10 min, not a
scan count. It governs what is announced - the log line, the AI note, the
notification, the still-missing list. The map's alert list still shows the
cell from the first scan that meets the rule, since that is the measurement.
`tools/check_silence_episodes.py` drives it with a fake clock; **seen
failing** against v3.2.149 (no such method).

---

## F-2026-10-05-06 — four flagged "long links" were one bad packet each, and a balloon poisoned five gates

The operator ran four v3.2.151 propagation bundles through ChatGPT and shared
the readings. All four answered (1) anomalous, (2) not an opening, (3) path
not established - correct, and the bundles' caveats did their job. What none
could see, because the bundle does not carry it, is the sender's own record:

| link | km | the packet put the sender at | the station's record says |
|---|---|---|---|
| STN138-1 -> STN139-10 | 2,585 | 40.59 N 53.53 E (Caspian coast) | LoRa iGate/digi, 40.59 N 22.98 E (Thessaloniki), 12,819 packets |
| STN140-5 -> STN141-3 | 3,883 | 26.29 N 14.03 W (Western Sahara) | mobile tracker, 50.27 N 19.13 E (Katowice), 7,518 packets |
| STN142 -> STN143 | 371 | 60.39 N 8.44 E | iGate on Graakallen, 63.42 N 10.26 E (Trondheim), 138,999 packets |
| STN144-9 -> STN145-11 | 1,487 | 54.09 N 38.23 E | **"LoRa APRS Balloon DIGI"**, balloon symbol |

Three are one corrupt position in an otherwise steady station - a jump of
hundreds to thousands of km in minutes that no station makes. The fourth is
a balloon: `PROP_MAX_ALT_M` excludes balloons only by the altitude in the
packet, and this one sends none, so its line-of-sight reach was measured as
propagation.

**The balloon did damage.** Between 15:07 and 16:07 CEST it was flagged nine
times at five gates, and each link was folded into that gate's baseline
afterwards, as designed:

| gate | mean at first flag | mean at a later flag |
|---|---|---|
| STN145-10 | 10.2 km | 100.1 km |
| STN145-11 | 55.4 km | 139.6 km (bar 166 -> 1,363 km) |
| STN146-10 | 25.4 km | 96.9 km |
| STN147-L1 | 2.1 km | 61.0 km |
| STN148-L1 | 4.0 km at 53 samples | - |

F-2026-08-26-01 still holds: transient poison washes out at alpha 0.05 over
about 1,900 samples, and no reset should be written. But a quiet gate takes
weeks to get there, and meanwhile it cannot flag a real opening. That entry's
cure was upstream - STN062 healed "once the parser stopped feeding it
impossible positions" - and so is this one's.

**Also found:** the prefix table has Norway as `LA|LB|LC|LN`, but LA-LN is
all Norway; STN142 read as "no allocation known".

**Why the check is not there now:** `ingest()` runs `rec.update_from_parsed()`
before `_ingest_prop_link()`, so by the time a link is measured the record
already holds the new, possibly bad, position; the previous one is gone.

**What it suggests (not decided):** keep the sender's previous position and
time before the update, and leave a link out of both the anomaly decision
and the gate baseline when the implied speed from there is impossible
(over ~1,200 km/h - an airliner's ground speed); leave out a sender whose
type is `balloon` whatever its packet says about altitude; widen Norway to
`L[A-N]`; and put the sender's type and previous position in the bundle so
a reader can see the jump.

---

## F-2026-10-06-01 — against an outside reference, the propagation map catches the long paths and misses most of 250-500 km

The operator's point: the map showed many openings when it was first built,
the rules were tightened one fault at a time, and most of it went - never
measured against anything outside itself. A reference was looked for and a
first snapshot compared on 2026-10-06 (about 07:00 CEST).

### Reference sources surveyed

| source | what | usable as |
|---|---|---|
| vhf.dxview.org (NG0E) | APRS-IS, 144 MHz only; per-node footprint against its own typical; `text_display?reg=...&dist=250` lists grid-to-grid paths with km | **path-level reference**, same feed as ours |
| PSKReporter API | FT8/FT4/JT65/MSK144 reception reports with both locators; "no more often than once every five minutes" | path-level for 2 m digital, **after removing EME (JT65, thousands of km) and meteor scatter (MSK144)** |
| cluster.f5len.org `html/144.html` | DX cluster spots, sometimes two locators and a mode tag (`:TR:`, `:ES:`, EME) | event-level corroboration only: 40 spots, 8 with two locators |
| dxrobot.gooddx.net (feeds G7IZU) | text logs of 50/70/144 MHz Es and aurora | Es / aurora events |
| G7IZU / LiveMUF (G7RAU) | maps from cluster spots | no data feed |
| DXMaps (EA6VQ) | 144 MHz spots by mode | **reuse forbidden** on its page |
| MMMonVHF | TR/ES summaries, ON4KST, PSKReporter | no API found |
| Hepburn, F5LEN tropo forecasts | forecast images | a prior, not an observation |

### The snapshot

Our flagged links of the last 4 h against dxview's paths of 250 km or
more, a match being the same pair of 4-character squares within one square
either way:

| region | 250-299 km | 300-499 km | 500 km + |
|---|---|---|---|
| Europe | 5 / 24 | 5 / 13 | 3 / 4 |
| North America | 3 / 39 | 13 / 27 | 2 / 2 |
| **all** | **8 / 63 (13 %)** | **18 / 40 (45 %)** | **5 / 6** |

Examples that agree: JN64/JN74 <-> JN80 at 550 km (ours STN149-1 -> STN150-2/-3,
549-551 km), IN99 <-> JO10 at 340 km (ours 327 km). Missed: JN45 <-> JN81
790 km, JO40 <-> JN57, JN39 <-> JN26 and most of North America's 250-300 km
paths. PSKReporter, unfiltered, matched 3 of 33 reports over 250 km - but
those 33 were mostly EME and meteor scatter, which an APRS map should not
match.

**Reading.** The long end works. The loss is 250-500 km - exactly the range
of ordinary 2 m tropo - and it comes from the 300 km floor, the per-gate bar
and the requirement that a link be flagged at all. What this snapshot cannot
say: whether the missed paths reached us and were rejected (and by which
rule) or never reached us, because only flagged links are kept. The windows
also differ (ours 4 h, dxview's unstated). It is one morning, not a rate.

---

## F-2026-10-06-02 — replaying 29 hours of the raw feed: the 250 km floor doubles the openings; bad packets are a fifth of today's flags

Follows F-2026-10-06-01, without reading any outside site. The raw log
(`/var/log/aprs/packets.log*`, 2026-10-05 01:26 to 2026-10-06 06:37 CEST,
9.0 M lines) was replayed read-only through the live parser and the live
link rules, seeded with the gate baselines and station positions of the
2026-10-05 04:17 backup. 764,883 direct RF links were measured:

| km | <=100 | 100-200 | 200-250 | 250-300 | 300-500 | 500-1000 | 1000-2000 | 2000-5000 |
|---|---|---|---|---|---|---|---|---|
| links | 687,285 | 62,133 | 6,499 | 4,670 | 1,509 | 1,259 | 1,097 | 431 |

"Suspect" = an impossible jump from the sender's own previous position
(over 100 km at over 1,200 km/h) or a balloon (symbol `/O` or "balloon" in
the comment, since such packets often carry no altitude): 772 jumps and
1,369 balloon links, at 159 gates.

| per day | flagged | 250-300 | suspect among them | flagged, suspects out | openings (field), suspects out | openings (gate rule) |
|---|---|---|---|---|---|---|
| V0 today's rules | 294 | 0 | 57 | 238 | 44.4 | 2.5 |
| V1 floor 250 km | 481 | 187 | 59 | 422 | **90.5** | 9.0 |
| V2 suspects kept out of the gate baseline | 365 | 0 | 124 | 241 | 45.2 | 3.3 |
| V3 = V1 + V2 | 595 | 230 | 169 | 425 | **93.0** | 9.9 |

Openings here are counted once per field per 30 min, which is not the
live episode logic; read them as relative, not as the number the map shows.

**Reading.**

- **The floor is the lever.** 250 instead of 300 adds about 185 links a
  day, all in 250-300 km - the band F-2026-10-06-01 found 13 % caught - and
  doubles the openings (44 -> 90 a day). Most fields that gain were already
  opening (EM 19 -> 30, JN 15 -> 26, FN 3 -> 14 under V3).
- **A fifth of today's flags are bad packets.** 57 of 294 a day are jumps or
  balloons; taking them out of the map's openings costs nothing real.
- **Protecting the baseline changes little in 29 h** (+3 flags a day), but
  it is what keeps particular gates alive: with and without the suspects,
  STN139-10's bar is 358 vs 1,941 km, STN148-L1 12 vs 1,160, STN151-10 36 vs
  1,102, STN147-L1 8 vs 684 - four gates deaf below 1,000 km only because of
  them. Over weeks the effect accumulates.
- **The gate rule** (one gate, two distinct distant senders in 30 min) adds
  2.5 -> 9.9 openings a day under V3. F-22 kept it "reported, not acted on"
  because a misplaced gate would manufacture openings; that reason still
  holds and is not answered here.

Not established: how many of the 184 new 250-300 km links a day are
propagation rather than a high site's routine reach. The gate's own bar
catches the latter only where it exceeds 250 km, which F-2026-08-26 put at
about one gate in ten.

---

## F-2026-10-06-03 — stations injected over the internet under someone else's login were counted as radio witnesses

The operator sent a screenshot of South India: five adjacent silence cells,
four grey and one red (MJ88, "Regional silence (possible outage)").

**What it was.** STN152-13 is an internet-connected Raspberry Pi Pico
weather station near Mumbai (MK68). Besides its own beacons it sends
position beacons for about twenty Kerala and Tamil Nadu repeaters under
their callsigns:

    STN153>APRS,TCPIP*,qAS,STN152-13:!0853.45N/07636.08Er STN153 Repeater 145.350Mhz

None of them is heard on air. When the Pico stopped (2026-10-05 07:09 CEST)
all of them fell silent at once - same 309 s cadence, same moment - and,
spread over MJ88, MJ89, MK80, MK81 and MK91, drew a regional pattern.

**The fault.** `last_gate` takes the name after the q-construct. For
`TCPIP*,qAS,STN152-13` that is the login that injected the packet, not an
igate that heard anything, and `gate_independence()` only recognises the
`T2*`/`FIRST`... servers as internet. So the four grey cells read
"IGate failure" and MJ88, where a fifth station (STN154-7) came in through
T2GREECE and was the one novel face, read "possible outage". The same error
F-2026-09-29-01 fixed for the test answer (`qAS` + `TCPIP*` is internet) was
still in the silence detector.

**How common.** In six hours of the raw feed, 1,945 distinct callsigns
arrived `TCPIP*,qAS,<another login>` - STN155-1 alone carried 556,
BrandMeister's DMR gateways (BM2222, BM2142POS) hundreds. Measured on the
live threshold cells (2026-10-06 ~07:40 CEST), each silent station's last
packet looked up in the 29 h log (the in-memory `last_packet` is empty
after a restart, which made a first attempt read 3 of 250):

| | |
|---|---|
| threshold cells / alerting | 53 / 12 |
| silent stations, all found in the log | 254 |
| ... last packet injected under another login | 35 (STN152-13 20, STN156 2, STN157 2, others) |
| cells touched | 13 |
| ... that would have no local witness at all | 10, among them **3 of the 12 alerts** (GF25, MJ88, PH57) and the four grey South India cells |

**What it suggests (not decided):** treat a station whose packet came with
`TCPIP*` as internet-gated whatever name follows the q-construct - store its
gate as `TCPIP/<login>` so it survives a restart, count it with the
backbone in `gate_independence()`, and say "over the internet" where the
gateway answers "last gated by". Records already silent keep their old gate
until heard again.

**Applied, v3.2.154.** `StationRecord.update_from_parsed()` records such a
gate as `TCPIP/<login>` (own login stays self-gated; RF and T2 paths
unchanged); `is_backbone_gate()` counts the prefix as internet, so
`gate_independence()` puts these stations with the backbone and a cell made
of them reads `backbone` / no local witness; the gateway's "last gated by"
answer says internet. `tools/check_injected_gate.py`, **seen failing** (4)
against v3.2.153. Not done: rewriting the stored gate of records already
silent - they keep STN152-13 until heard again, a one-off fix from the raw
log needing a separate decision.

---

## F-2026-10-06-04 — the 10 min hold cut alerts as replayed; the AI note swung from "unknown" to "power outage"

The two reads HANDOFF set for a full day after v3.2.150 and v3.2.148,
taken 2026-10-06 20:30 CEST from the journal and `silence_history`.

**Alert count.** `[silence] ALERT` lines: **134** on 2026-10-04, **87** in
the 24 h from 2026-10-05 12:00 (v3.2.150 live since 11:01). -35 %, against
-38 % (about 79) in the F-2026-10-05-05 replay. As predicted.

**The AI note's verdict moved the other way, too far.** Cause labels on the
notes of distinct alert episodes:

| | notes | unknown | power_outage | other |
|---|---|---|---|---|
| 3 days before v3.2.148 | 372 | 365 (98 %) | 3 | 4 |
| since v3.2.148 (2026-10-05 06:05) | 132 | 36 (27 %) | **96 (73 %)** | 0 |

Before, the context told the model a wide spread "argues against one power
or infrastructure event" and it said so 98.8 % of the time. v3.2.148 removed
that and named UPS, battery and solar as reasons one outage staggers - and
the notes now read "Multiple stations ... went silent over a spread of
hours, consistent with a mains power outage" at medium confidence. Neither
is a measurement: the same evidence (a spread, a lone first drop, some
returns) was read one way and is now read the other. The live alerts of
2026-10-05 showed 8 of 12 with a lone first drop and returns in 8 of 11
long episodes - the drop-out signature at least as often as the outage
one.

**Not fixed here.** What it suggests: state the facts without the
mechanism - or give both mechanisms equal weight and ask for `unknown`
unless the opening cluster, the returns and the gates point the same way -
and re-read the label mix a day later.

**Applied, v3.2.156.** `_onset_context` now gives both readings with equal
weight - stations dropping out one by one, or one mains failure where
stations on backup power last longer - names backup power once, generally,
instead of listing devices, and ends: unless the spread, the opening, the
returns and the gates point the same way, answer cause "unknown". The
evidence bundle's timing caveat and the popup note say the same.
`check_onset_facts` requires the generic phrase, the drop-out reading and
the "unknown" rule, and refuses the device list; **seen failing** (8)
against v3.2.155. Re-read the label mix a day after it deploys.

**Re-read 2026-10-08 22:45, after v3.2.156** - first note per (cell, since),
the deaf hours of 2026-10-07 left out (their rows are voided):

| | notes | label |
|---|---|---|
| 3 days before v3.2.148 | 356 | 98 % `unknown/low` |
| v3.2.148 -> v3.2.156 | 125 | 80 % `power_outage/medium` |
| v3.2.156, before the outage | 18 | **100 % `unknown/low`** |
| v3.2.156, since the feed came back (23.6 h) | 22 | **100 % `unknown/low`** |

The swing reversed completely. On this sample `unknown` is defensible: the
notes state spreads of 7.5-21 h (17 of 40 give one) and only one opening
cluster (2 of 6) - not the shape of one mains failure, where most stations
drop together and only those on backup power trail. What the sample cannot
show is whether the note says `power_outage` when the facts do agree: no
such episode occurred in the 40. The label carries no information until one
does. Ways to find out: wait for a real one, or run the note prompt once on
a constructed tight-onset case (a few AI calls). No change made.

**Probed 2026-10-08 23:xx with constructed alerts** - a real AgentManager on
the host, its registry replaced by 8 silent and 6 heard stations in one
square, three gates heard a minute earlier, the live AI settings (3 calls):

| case | onset | note |
|---|---|---|
| A | all 8 within 2 min, none back | `power_outage/medium` |
| B | 6 of 8 within 15 min, 2 trailing 3 h later, none back | **`unknown/low`** |
| C | over 9 h 20 min, 1 of 8 in the opening | `unknown/low` |

A and C are right. **B is the case F-2026-10-05-03 was about** - unprotected
stations stop together, those on UPS, battery or solar trail by hours - and
the note calls it unknown: the spread is over 30 min, so v3.2.156's line
"unless the spread, the opening, the returns and the gates point the same
way, answer unknown" is added, and the model reads a 3 h spread as mixed
even with 75 % in the opening and no returns. The 40 live notes could not
show this; no such episode occurred.

Suggested (not applied): decide "they point the same way" in code - most of
the silent set (at least 3 and about two thirds) in the opening window and
none back - and say so in the prompt instead of the unknown rule.

**Applied, v3.2.166.** `_onset_context` decides "they point the same way" -
the opening holds at least 3 and two thirds of the silent set, and none came
back - and says so ("6 of 8 stopped together and none came back - the shape
of one mains failure, with the stations on backup power trailing"); the
unknown rule is kept for every other wide spread. The same three constructed
cases through the live AI settings: A `power_outage/medium`, **B
`power_outage/medium`** (was `unknown/low`), C `unknown/low`.
`check_onset_facts` holds A, B, C and B with one station back; seen failing
on B against v3.2.165.

---

## F-2026-10-07-01 — hiding the settings column left a strip of the map without tiles

The operator sent a screenshot of the admin Map tab with the settings column
hidden: the right ~360 px of the map were black. Markers and cluster
bubbles were drawn there, the OpenStreetMap tiles were not.

**The fault.** Leaflet measures its container once and afterwards listens
only to the window's `resize` event. The gear button (`toggleSidebar()`)
hides the column with a class on `<body>`; the window does not change size,
so Leaflet went on believing the map had the old width. Markers are placed
by coordinates and still land in the wider box; tiles are requested only
for the width Leaflet knows about. The same holds for anything that resizes
the map's box without the window - the alert and still-off-the-air lists
opening above it change its height.

**Measured** in headless Edge at 1280 px, against the page as served:

| | box width | Leaflet width | tiles reach |
|---|---|---|---|
| column shown | 876 | 876 | 893 |
| column hidden, before | 1256 | **876** | **893** |
| column hidden, after | 1256 | 1256 | 1339 |

The 363 px gap is the column's width, as in the screenshot. A first attempt
in the desktop app's own browser read 900 against 1280 for **both** versions
and proved nothing: with Claude's window minimised that page draws no
frames, `requestAnimationFrame` never fires, and a ResizeObserver reports
only on a frame. A test of anything layout-driven needs a page that renders.

**Applied, v3.2.157.** `initMap()` puts a ResizeObserver on the map's own
box that calls `map.invalidateSize()`, so every cause is caught, present
and future, rather than one call added to `toggleSidebar()`.
`tools/check_map_resize.py`, **seen failing** against v3.2.156.

---

## F-2026-10-07-02 — an agent that never heard a packet was not deaf: 776 false silence alerts

The host came up without a network for about 5 h 40 min after an automatic
kernel-update reboot (an OS fault, recorded outside the repository). The
agent started and ran the whole time. It heard nothing.

**What it did:** F-2026-08-14-35's rule is that with no feed nothing is
judged - "if we have heard nothing for ten minutes, everyone looks silent and
none of it is true". The guard reads

```python
if (self.last_ingest_ts
        and (time.time() - self.last_ingest_ts) > self._DEAF_AFTER_S):
```

and `last_ingest_ts` is 0 until the first packet. A process that has never
heard anything is therefore **not** deaf. Measured from the journal:

| boot | network | `[silence] ALERT` | `feed deaf` lines |
|---|---|---|---|
| 03:31-08:23 | none | **747** | 0 |
| 08:24-09:11 | none | **29** | 0 |
| 09:13- | yes | 0 by 09:40 | 0 |

Plus a false `[prop] cleared: EM` at 03:47. Telegram, the AI notes and
Bluesky could not reach anything, so nothing left the host - by luck, not by
design. But the episodes and the missing list were persisted: the restart
with network restored the list, and the first scan logged **8,070** "back on
the air" (6,813 of them at 09:29), each a station the deaf process had put
there. Entries not yet heard again are still on it, and the history
snapshots of those five hours hold alerts that never happened.

**Second, separate effect.** Once the feed returned, every station was
judged against a last packet from before the outage: 1,355 cells met the
silence rule at 09:16, 93 at 09:40, as stations were heard again. Time the
agent did not listen was counted as time the stations were silent.

**What it suggests (not applied):**
1. Deaf also when nothing has been heard since the process started and it
   started more than `_DEAF_AFTER_S` ago - the F-35 rule with its hole
   closed.
2. After a deaf period, or a gap between the newest stored `last_seen` and
   the first packet of this process longer than `_DEAF_AFTER_S`, a
   station's silence clock starts no earlier than the end of that period:
   silent only after being listened for and not heard for 3x its interval.
3. A missing-list station not heard since such a period is "unknown", not
   "back on the air" - otherwise point 2 repeats F-35's false retractions.
4. The false entries on the missing list and in the history snapshots of
   2026-10-07 03:31-09:13 are not cleaned yet.

**Fixed in v3.2.158**, all four points, with one change to the draft.

1. `deaf_since()`: nothing heard and up longer than `_DEAF_AFTER_S` is
   deaf, dated from the start. Not deaf in the first ten minutes, as
   drafted - the offline checks build a registry and judge it at once. The
   agent's own beacon, fed in from the outbound log, no longer counts as
   hearing.
2. `_silence_clock()`: a break is two packets more than `_DEAF_AFTER_S`
   apart, the first packet of a process measured against the newest stored
   one; a station's clock moves to the end of each break it did not cross
   its threshold before. **The draft knew only the newest break, and the
   check showed why that is wrong:** a station listened for 1,200 s between
   two breaks, against a 1,800 s threshold, was called silent and dated
   inside the first. Every break is walked now (kept 7 days, at most 200).
   Started after a break with no packet yet, nobody is silent.
3. `silence_state()` adds `unknown` - deaf, or not yet listened for since a
   break - and `_heard_again()` keeps such a station on the missing list.
4. `_DEAF_PERIODS` holds 2026-10-07 03:31-09:45 CEST (to 09:45 because the
   09:27 and 09:39 snapshots, 255 and 43 cells, were point 2's effect).
   At every start, idempotently: missing-list entries flagged inside it
   leave the list and are kept under meta `missing_voided`; episodes opened
   in it are dropped; history rows are moved to `silence_history_void`.
   Measured before the deploy, read-only: **23,773 of 45,742 stored rows
   (52 %)** were from the deaf hours - and the history is what the
   recurrence test reads to call a new alert "the same thing again" - plus
   **1,768 of 3,440** missing-list entries, and **965** episodes the deaf
   process had checkpointed, restored at 09:13.

`tools/check_unheard_time.py`: failed 6 ways on v3.2.157, and point 8 (the
void) fails with either half of it removed.

---

## F-2026-10-07-03 — user documentation had become the project's working notes

**Source:** operator, asking for the GitHub READMEs to be checked · **Verdict:** our fault

Everything committed here is published, and the README, HELP, LICENSE and
config template are read by people who run the software. Found on
2026-10-07:

| what | where |
|---|---|
| development history inside user documentation | README feature rows of 3,816 and 2,771 characters: "before they did, no gate ever reached...", figures from one day's feed, the release that removed the PWA cache, the journald measurement in the logger example |
| a measurement and a finding id | `aprsconfig.toml.template`, the callsign comment |
| an internal note filed as documentation | `docs/README-pending.md`, a record of how a README decision was taken |

**Fix:** the README rows say what the software does and how to set it; the
template comment keeps the advice and loses the anecdote; the note is
removed. `tools/check_public_text.py`, run on every push by
`.github/workflows/public-text.yml`, fails on (1) an identifier the operator
has asked to keep out of the repository, in any tracked file - held as
SHA-256 hashes, so the check does not publish what it guards - (2) finding ids, working-note names, the live instance's hosts and paths,
or the assistant, in README, HELP, LICENSE and the config template, and (3)
a README line past 2,000 characters. Seen failing on the old text before it
passed.

**What the request was about.** The details of a second user's account on
the project's server - login, home directory, service, key comment, the
address it logs in from, the site it serves - were discussed while it was
set up. Searched for every one of them: the working tree, all commits on
all branches (`git log --all -S`) and every GitHub release note. **None
were ever in the repository**; they live in the operator's own notes
outside it. They are the check's list now, so they cannot arrive unnoticed.
Probed: each is caught in context, and neither the authors' credits nor the
Turkish "art arda" trips it.

**Correction, same day.** The first pass also removed TA3EKM's name and
GitHub links from the README, LICENSE and About box, reading "a username"
in the request as his. He is one of the program's main authors and is
credited there on purpose; it was undone before anything was pushed.

**Not covered:** `docs/` - HANDOFF, FINDINGS, NEXT, the audits and release
drafts - is a working record in a public repository by design, outage
notes and decisions included.

---

## F-2026-10-07-04 — v3.2.158 stopped the live agent hearing anything after its first seconds

**Source:** found while reading the AI-note label mix · **Verdict:** our fault, mine

v3.2.158 added the break bookkeeping to `StationDB.ingest()` and named its
timestamp `prev`. In that function `prev` already held the station's
previous position, `(lat, lon, last_seen)`, passed on to
`_ingest_prop_link()`. The first packet gated over RF by a gate with a known
position raised `TypeError: 'float' object is not subscriptable` there.
`_track_stations()` runs inside `broadcast_logs()` with no guard, so the
exception ended that task: no packet reached the registry, the map, the
stats, the silence watch or the propagation watch again, while the APRS-IS
connection stayed up and the extensions (the AI gateway among them) kept
working on their own path.

Measured live at 15:14: `/api/counters` `packets: 0`, `/api/silence`
`deaf: true` since 15:01:26, 14 s after the start; the 11:01 start the same
at 11:02:12. **No silence snapshot from 11:02 to the fix**, no
`[silence] ALERT`. The deaf guard did what F-2026-10-07-02 built it for -
the process heard nothing, so it judged nothing - which is why this showed
as silence rather than as false alerts.

Why nothing caught it: `check_unheard_time.py` ingested packets only from
gates the registry had never heard, so `_ingest_prop_link` returned before
reading `prev`. The outside uptime check would have - it requires the packet
count to grow - but GitHub's scheduler had not run it since 07:43 UTC.

**Fixed in v3.2.160:** the name is `last_heard`; `_ingest_line()` keeps one
packet's failure to that packet (journal with traceback the first time, then
counted by type); `broadcast_logs()` runs the trackers inside a try so the
log stream outlives them. `tools/check_ingest_survives.py` ingests a moving
station through a gate with a known position; on v3.2.159 it fails 4 ways,
the first with the live error verbatim.

---

## F-2026-10-07-05 — the agent's own beacon hid an eight-hour break, and 946 cells alerted

**Source:** checked after v3.2.160 deployed at 23:12 · **Verdict:** our fault, mine

v3.2.160 heard again at 23:12:28 after F-2026-10-07-04's eight deaf hours,
and within a minute `/api/silence` had **946 alerting cells, 27,982 silent
stations** - everyone judged against a packet from before 11:02. F-2026-10-07-02
point 2 was written for exactly this and did not fire: a break was found by
comparing the first packet with the newest stored `last_seen`, and the
agent's own Fixed Beacon, fed into the registry from the outbound log every
15 minutes whether or not anything is heard, kept that value fresh. I saw
this edge while writing v3.2.158 and judged it minor; no check had a beacon
in it.

**Fixed in v3.2.161:** the checkpoint stores `last_ingest_ts` - the last
packet really heard - and the list of breaks; a restart restores both and
measures its first packet against the former, not against `last_seen`.
Known deaf periods are loaded as breaks: `_DEAF_PERIODS` gains 11:02:12 ->
23:12:28, whose record is void until 23:50. `check_unheard_time.py` case 9:
an 8 h break with the own beacon fresh in the registry.

---

## F-2026-10-07-06 — after a break the map went empty, and said nothing about why

**Source:** operator, 23:2x, reporting every alert gone, the chronic purple cells too, and suspecting the rule · **Verdict:** our fault;
the rule was right in direction and too slow, and the page was silent

After F-2026-10-07-05 the live map held **1** cell where the night before
held about a dozen alerts plus grey and purple ones. Measured on an online
backup of the live database at 23:30, 18 minutes after the feed returned,
four rules on the same data:

| rule | silent stations | cells meeting the rule | alerts |
|---|---|---|---|
| A no breaks (to v3.2.157) | 8,639 | 163 | 81 |
| B 3 intervals after a break (v3.2.158-161) | 1,008 | 1 | 1 |
| C 1 interval after a break | 1,296 | 4 | 1 |
| D total time listened | 1,164 | 3 | 2 |

Of the 7,634 stations A called silent and B did not, **7,246 were last
heard 09:13-11:02** - alive just before F-2026-10-07-04's deaf hours, and
not heard since only because they beacon slowly (median interval 67 min).
A's 163 cells were mostly false. But B made each of them wait three
intervals: the median would have been judged at 02:32, the 90th percentile
at 06:17; with one interval, 00:18 and 01:34. And the map showed the
emptiness as an all-clear - F-35's mistake again, from the other side.

**Fixed in v3.2.162** (the operator chose both):
- `_silence_walk()`: after a break a station is silent once its whole gap
  exceeds its threshold and it has been listened for one interval (at
  least 15 min) since the break. The 3x margin is for jitter while we
  listen throughout; an alive station is heard within an interval of the
  feed returning. The 09:16 flood of F-2026-10-07-02 came minutes after the
  break, inside that interval. Cost: just after a break, one missed beacon
  can show a station silent where it normally takes two.
- `/api/silence` carries `awaiting` and `listening_since`; the map's amber
  bar says the feed came back at that time and how many stations are not
  judged yet, rather than leaving an empty map to read as nothing silent.

On the same snapshot the new rule gives 9 cells and 7,144 awaiting.
`check_unheard_time.py` fails 3 ways on v3.2.161.

---

## F-2026-10-08-01 — the 250 km floor did not double the openings; it lengthened them

**Source:** the read HANDOFF set for a day after v3.2.153 · **Verdict:**
measurement, no change

F-2026-10-06-02's replay predicted openings about 44 -> 90 a day with the
floor at 250 km. Read live on 2026-10-08 06:33 CEST from `prop_history` and
the journal's `[prop] OPENING` / `cleared` lines. The floor went live with
v3.2.154 at 2026-10-06 08:04; 2026-10-07 03:31-09:13 and 11:02-23:12 are
left out as not listened (F-2026-10-07-02, -04).

| | openings | listened | a day | episode median | episode mean |
|---|---|---|---|---|---|
| before (09-22/24 -> 10-06 08:04) | 486 | 292 h | **39.9** | 40 min | 56 min |
| after | 43 | 28.6 h | **36.0** | 45 min | 107 min |

- **The floor works:** 34 of the 91 links in the new openings (37 %) are
  250-300 km, and 23 of 43 openings would not exist without them.
- **The count did not move.** Before, it ranged 22-50 a day. The replay
  counted once per field per 30 min and said itself that it was not the
  live episode logic; live, more links keep a field's episode open longer
  instead of opening new ones - mean duration doubled, and the time some
  opening is open rose from about 2,260 to 3,770 minutes a day.
- **Openings that need no 250-300 km link fell** to about 17 a day. Not
  established why. Candidates, unverified: v3.2.153 keeps suspect links
  (jumps, balloons) out of openings - 105 of 200 live links were suspect
  on 2026-10-06 - and v3.2.154 counts injected-station gates as internet.

Small sample: 28.6 listened hours, 42 closed episodes. Re-read over full
days once the feed has been steady (from 2026-10-08).

**Correction, 2026-10-08 (same day): the floor does add openings; the
before/after comparison was confounded, and two readings above are wrong.**
The raw feed `/var/log/aprs/packets.log*` (2026-10-06 16:55 -> 2026-10-08
06:37, 9.9 M lines, after the floor went live) was replayed locally through
the live `ingest()` and the live opening logic (5-min scans, 30-min window,
one episode per field), seeded with the 2026-10-06 04:17 backup. Checked
against the live record: in the hours the agent listened, live 27 openings,
replay 30. On the same 37.7 h:

| | floor 300 km | floor 250 km |
|---|---|---|
| suspect links in grouping | **24.8 a day** (the old rules) | 38.2 |
| suspect links out | 19.7 | **33.7** (live now) |

- **The floor adds about 70 %** of openings (19.7 -> 33.7), not 100 % as the
  replay of F-2026-10-06-02 counted it. "The count did not move" above is
  wrong: these days were quieter - the old rules give 24.8 a day on them
  against 39.9 live over the two weeks before.
- **"23 of 43 openings would not exist without 250-300 km links" was a bad
  counterfactual:** under a 300 km floor many of them open later, on the
  next long link. The same-period count is the right one.
- **Episodes did not lengthen, they multiplied:** floor 250 vs 300 on the
  same links, 52 vs 30 episodes, median 38 vs 50 min, mean 60 vs 64; the
  time some field is open is +62 % (1,975 vs 1,221 min a day). The live
  mean of 107 min above came from a few long episodes in a small sample.
- **Suspect links: 344 of 816 flagged links (42 %)**, 343 position jumps
  and 1 balloon. Keeping them out of grouping costs about 4.5 openings a
  day (-13 %); 14 of the 60 openings with them kept in carried one.

---

## F-2026-10-08-02 — the registry's memory, and what compressing the feed log buys

**Source:** AUDIT-2026-10-08 O2 and O4 · **Verdict:** measurement; O2 no
change, O4 applied

**Memory (O2).** The live process sits at 0.5-1.3 GB RSS. Loading last
night's backup (302,658 stations) under `tracemalloc`: **350 MB** for the
registry (≈1.2 KB a station: the row values kept 139 MB, the records 109 MB,
the decoded `hour_counts` lists 88 MB) and **105 MB** for the map's slim
cache (302,658 dicts of 11 keys). `StationRecord` already has `__slots__`,
so the audit's first idea was done long ago. What is left - `hour_counts` as
an array, the slim cache as tuples - would save about 100 MB, a tenth of
RSS, on a host with 5.5 GB free. Not worth the risk; not done. The slim
rebuild took 1.95 s on this workstation (F-36's 7.85 s tail not reproduced).

**Feed log (O4).** `log_compress` (new, default off) gzips each rotated
copy in a thread. On the host the five existing 200 MB copies became 76 MB
each - **2.6:1**, not the 4:1 first guessed - 1.1 GB -> 482 MB. Set there to
`log_backups = 28`, about a week (a copy fills in about 6 h), about 2.1 GB.
`tools/replay_feed.py` reads `.gz` as it is.

---

## F-2026-10-10-01 — the Panama M7.7: a real but small drop, and the quake left out of what the operator reads

**Source:** operator, 2026-10-10, asking whether our algorithm missed outages after the previous day's large Panama quake, when power cuts alone should have taken beacons down · **Verdict:** detection right by its rule; three of our faults in
what reaches the operator; one design limit

**The event.** USGS: M7.7, 2026-10-09 17:56:06 UTC, 7.59 N 80.77 W (Azuero
peninsula, 13 km deep), PAGER red, then M6.6, M6.0 and a dozen M5+ overnight.
The agent was listening: the last feed break was 2026-10-07.

**What the beacons did.** From the raw feed log (`/var/log/aprs/packets.log*`,
HP/HO sources, objects out), 102 Panamanian stations were heard in the hour
before the quake. **15** then went quiet for longer than their own threshold
(and 30 min); 2 were mobiles, so **13 fixed stations**, most back within 1-2 h.
Same measure every 30 min over 3.5 days, feed breaks excluded, 115 anchors:
median 1 fixed station going quiet, p90 4, **the quake half-hour 13 of 85
(15 %) and the next 12 - the two highest.** A real signal, and small: 85 % kept
beaconing, among them all four stations within 40 km of the epicentre
(STN158-4, STN159-4, STN160-2, STN160-15).

**Why no big outage showed.** The 13 fell in four cells - FJ09 6, EJ88 3,
EJ98 2, FJ08 2 - none near half its operators (FJ09: 3 operators of about
25). The per-cell rule (>= 3 silent, >= 50 % of operators) is right not to
call any of them a regional outage. It still alerted EJ88 at 20:12 UTC
(3/12, two of the three silent since before the quake), EJ98 at 02:23 and
FJ09 at 08:03 the next morning.

**Our faults.**

1. **The digest drops the quake.** `_format_silence_msg` adds a `🌍` line per
   USGS candidate; `_format_silence_digest`, which the host sends
   (`silence_digest_mins = 60`), does not. The 22:39 and 23:39 CEST digests
   that carried EJ88 said nothing about an M7.7 266 km away.
2. **The AI note left it out.** Run on the host with the alert's own `since`
   values, `_cell_quakes` returns the M7.7 for EJ88 (266 km), EJ98 (105 km)
   and FJ09 (288 km), so `_quake_context` was in the prompt. The note
   answered `[unknown/low]` with a timing-only sentence: the onset block's
   "answer cause unknown rather than choose ... from timing alone" stands
   above the quake lines, and the cause list has no earthquake.
3. **The quake reached EJ88 by four minutes.** A candidate had to fall
   before `since` + 10 min, and `since` is when the FIRST silent station
   crossed its threshold - here STN161, silent since before the quake, at
   18:00:20 against the quake's 17:56:06. A quake after that is dropped
   whatever stops after it, from the map popup, the evidence file, the note
   and Telegram alike. Found by the probe below: its EJ88-shaped case had no
   quake in the prompt at all.

**Design limit.** A drop spread thinly over neighbouring cells - here 15 % of
a country's stations in the half-hour after a red-alert quake - meets no
cell's rule. Only a view anchored on the event (stations within R km of a
large quake, quiet-rate against their own baseline) would show it. Not built;
NEXT 18.

**Applied, v3.2.168.** All quake matching goes through `_alert_quakes`: a
candidate may fall up to the LAST silent station's last packet (`last_stop`,
new in the cell entry) + 10 min, not the first one's threshold. The digest
line carries the strongest candidate (`+N more`). The prompt's quake block
says per quake how many silent stations had already stopped before it, that
a quake is a candidate only for those after it and that a power failure it
caused is `power_outage`; for M6+ or within 100 km it asks for the quake to
be named in the summary. `check_quake_reaches.py` fails 4 ways on v3.2.167.

Probed on the host with the live AI settings, constructed EJ88 alerts (3 of
9 silent), one AI call each:

| case | v3.2.167 | v3.2.168 |
|---|---|---|
| E  EJ88's timing: 2 stopped before the M7.7, 1 after | no quake in the prompt; `unknown/low`, timing only | `unknown/low`, "2 stopping before and 1 after the M7.7 quake 266 km away" |
| F  3 of 3 within 10 min, just after it | `power_outage/medium`, names it | `power_outage/medium`, names it |
| G  EJ88's timing, no quake | `unknown/low` | `unknown/low` |
| W  EJ88's timing, an M4.6 453 km away | `unknown/low` (not matched) | `unknown/low`, not named |

---

## F-2026-10-10-02 — a quake's spread-out loss, measured against the rest of the world

**Source:** NEXT 18, after F-2026-10-10-01; the operator chose map only and
USGS PAGER yellow and above · **Verdict:** measurement, then applied

**Question.** Around one large quake, did the stations that were on the air
go quiet more than chance explains - whatever squares they fall in?

**Measure** (`tools/quake_watch_replay.py`, the raw feed log of 2026-10-06
22:39 to 10-10 15:09, 66,187 fixed stations eligible by the cell rule's own
exclusions). Near: fixed stations within R of the epicentre, heard within
their own threshold before the quake. Quiet: past their threshold at the
evaluation time E - as a snapshot at E, or cumulatively at any moment up to
E. Expected: the same share among every station farther than 1,000 km, same
moment. Test: binomial upper tail.

| Panama, cumulative | 30 min | 60 min | 3 h |
|---|---|---|---|
| M7.7, 150 km | 0/20 | 2/20, p 0.05 | 3/20, p 0.01 |
| **M7.7, 300 km** | 3/85, p 0.08 | **10/85, exp 1.5, p 3e-6** | 11/85, exp 2.1, p 1e-5 |
| M7.7, 500 km | 4/118 | 11/118, p 8e-6 | 12/118, p 5e-5 |
| M6.6, 300 km | 2/76 | 4/76, p 0.05 | 6/76, p 0.014 |
| M6.0, 300 km | 1/71 | 2/71 | 2/71 |

The snapshot found 7/84 at 60 min (p 3e-5) and only 3/84 at 3 h: the
stations came back within one to two hours, so the count has to be
cumulative.

**Ordinary hours.** 300 random places with at least 15 fixed stations within
150 km, at random times away from Panama and from the deaf minutes. R 300 km,
cumulative: p < 1e-4 at 60 min **1 of 300**, at 3 h 3 of 300; the 60 min one
is 102 of 677 stations around STN162-N, 2026-10-09 00:33 UTC - a real regional
event, not chance. At 500 km and 3 h it is 11 of 300: wider rings catch more
of the world's own outages.

**Applied, v3.2.169.** `StationDB.quake_watch_scan()` counts cumulatively
for 3 h after each USGS quake from M5.5 (watched from the first scan that
sees it - PAGER arrives later), near against farther than 1,000 km;
unusual = at least 5 quiet and p < 1e-4; a deaf scan marks the watch
interrupted and it is not judged. `/api/silence` carries `quake_watch` for
PAGER yellow, orange and red; the map draws a dashed ring (150 km below M7,
300 km to M7.9, 500 km from M8 - only 300 measured), orange when unusual,
grey otherwise, not clickable so the cells inside stay reachable; the dot at
the epicentre opens the numbers. No notification, as chosen. One scan over
the live registry (308,005 records) takes 0.4 s, only while a quake is
inside its 3 h. A restart inside those 3 h counts again from its first scan,
and the popup says from when. `check_quake_watch.py` fails 5 ways on
v3.2.168.

---

## F-2026-10-10-03 — stations at the North Pole: placeholders, misread latitudes, and a map that cannot draw there

**Source:** operator, 2026-10-10, three screenshots of the public map over
Greenland: a cluster of 8, zoomed in a cluster of 62, zoomed further one
icon with 61 more under it. "These count errors were always there, at the
pole they get absurd. A zoom control, no zoom level. No way to tell the
stations apart by name. Probably a long job; I am hesitant about fixing it,
but it is worth recording." · **Verdict:** measured, recorded, not fixed

**Who is there.** The registry holds 63 stations at 84 N or more, 17 heard
in the last 24 h. None is at the pole:

- **Placeholder positions.** `9000.00N/18000.00E` (and `W`): STN163-10,
  STN164-10 ("RX-only iGate"), STN165-7, STN166 and others - a station saying
  "no position" in a position field. `_on_earth` accepts 90/180, and 0/0
  too (STN167-0 sends `00000.00N/00000.00E`).
- **Misread latitudes.** `_RE_POS_UNCOMP` is searched, not anchored, so in a
  malformed field it finds a valid-looking part: STN168-D `38806.60N`
  (38 06.60 with a stray digit) reads as 88 06.60; STN169-B `28540.47N` as
  85 40.47; STN170-D `4420668800.00N` as 88 00.00.

**How often** (one day of raw feed, 7.0 M lines, 4.71 M with a position):
**3,298 position packets (0.07 %) from 54 sources** were matched inside a
longer digit run; **284** of them land at 84 N or more. Not all are wrong:
STN171-1 (570 packets) and NEVAMO put an object timestamp without its `z`
(`0915514526.39N`) and STN172-2 a leading `0` (`04257.33N`) - the match
reads their true position. MMDVM gateways with a stray digit (STN168-D,
STN170-D, STN173-D `373618.60N`, STN174-N, STN175-D) read a false one. A
plain "not after a digit" rule would drop the right ones with the wrong.

**Why the counts jump.** Web Mercator stops at 85.05 N. Below zoom 9 the
map buckets the stations of the visible area, fetched with the view's
bounds padded by 20 %; whether that padding reaches 90 N decides whether
the 60-odd pole stations are in the count - 8 in one view, 62 in the next.
From zoom 9 there is no clustering: identical coordinates stack under one
icon, with no spiderfy and no list of names. There is no scale or zoom
level shown, only +/-.

**Not measured:** what the misread positions do to propagation (a station
"at" 88 N heard by its own gate is a long link) and to silence cells.

Options and their cost: NEXT 19.

**Also found while measuring.** The South Pole is real: NZSP beacons -90/0
from Amundsen-Scott, so "90 is a placeholder" would have been wrong; the
placeholder is the 90/180 pair (also 9000.00S/18000.00E on Australian
fire-service objects). And 1,787 records sat at 0/0 (1,647 exactly), 530
heard in the last week - GPS without a fix, devices never set up; propagation
already refused them, the map drew them.

**Applied, v3.2.170** (at the operator's go-ahead). A match inside a
digit run is a position only after a valid 6-digit timestamp that lost its
letter or after one leading `0`; otherwise the packet has no position and is
marked `position_unreadable`. `_plausible()` refuses 0/0 within half a
degree, the 90/180 pair and anything north of 85.0511 N; the South Pole and
84 N stay. Positions are written only while a station has none
(`update_from_parsed`), so the parser alone would have left every stored
misread in place: at load a stored position is dropped when it is a
placeholder, or exactly the value the old rule reads from the stored packet
text (`misread_position`); every dropped value goes to meta
`positions_voided` (lat, lon, locator, reason), merged across starts. On a
copy of the live registry (308,141): **2,020 dropped - 1,845 placeholders,
175 misreads**, 605 of them heard in the last week; 193 stations now read
"position unreadable" in the map search. Misreads were not only at the pole:
STN176-12 stood in the South Atlantic, STN177 in Gabon, STN178 in the Red
Sea. One day of feed: 2,315 packets unreadable, 9,720 placeholders or off the
map. Five stations between 84 and 85 N stay drawn - their text says 84 and
the map can draw it. The map shows a metric scale under the zoom buttons,
and from zoom 9 stations on one point are one badge with their names listed
(each opens the station). `check_positions.py` fails 21 ways on v3.2.169;
`check_coords.py` now holds the inclusive boundary at 90 S, and 90 N as no
position.

---

## F-2026-10-10-04 — the map's badges counted the last two minutes of a continent

**Source:** operator, 2026-10-10, a screenshot of Europe with badges of 151,
187, 165, asking whether the region really had so few beacons · **Verdict:**
our fault, twice over; fixed in v3.2.171

**Measured** (live registry, the screenshot's area 25-72 N, 25 W-75 E):
16,749 stations heard in 15 min, 23,515 in 1 h, **29,014 in 24 h**, 40,735 in
7 days, 104,699 in the registry. The badges summed to about **3,000**.

**Why.** Below zoom 9 the browser bucketed `/api/stations?limit=3000&bbox=`,
most recently heard first: over Europe the last two minutes. The cap came in
v2.9.1 (2026-07-19) for the zoom-9 view, where an area rarely holds 3,000;
v3.2.42 (2026-08-15) moved the badges onto that request to fix Izmir showing
2 - the global list was the last 74 seconds - and wrote "zoomed right out both
are capped and it is a wash" without measuring at that scale. And under 3,000
the same request returned the area's whole registry, dead stations included:
one badge, two meanings, neither "stations here".

**The close-up view is not the same question.** Zoom 10 over Izmir holds 225
stations: 27 heard in 24 h, 61 in 10 days, 125 in 30. Drawing the ones heard
ten days ago is what this map does that others do not, and the operator wants
it kept: his boat, last heard 671 h ago before its LoRa came ashore, stands
where it was last seen.

**Applied, v3.2.171.** Below zoom 9 the server counts (`/api/clusters`,
`StationDB.slim_clusters`): every station of the view heard in the last 24 h,
bucketed on the browser's grid, no cap; a lone station comes back as its own
row. From zoom 9 every station is drawn as before, by age: heard within 24 h
full, 1-10 days half, older faint - the full ones are what the badge counted.
The legend says both. `/api/clusters` is not under `/api/stations/`, where
`{callsign}` would take it. `check_map_clusters.py` fails 7 ways on v3.2.170.

---

## F-2026-10-10-05 — 1,983 hotspots in the English Channel

**Source:** found while verifying v3.2.171 on the live map · **Verdict:** a
placeholder; applied in v3.2.172 at the operator's word

The biggest badge over Europe, once the badges counted the area, was 793
stations at exactly 50.000 N 3.000 W - open sea off Devon. They send
`5000.00N/00300.00W`, Pi-Star's default: MMDVM voice hotspots whose position
was never set. The registry held **1,983** at that point (790 heard in the
last 24 h) - gateways and their D-Star/C4FM/NXDN repeater objects from
Turkey (STN179-N, STN180-N), the US, Israel and elsewhere. Two more records
at 50.01 N are not the default and stay.

**Applied, v3.2.172.** `_plausible()` refuses exactly 50.0/-3.0, as it does
0/0 and 90/180; the load-time cleanup of F-2026-10-10-03 drops the stored
ones into `positions_voided`. `check_positions.py` holds the default and a
point one hundredth of a minute off it, which stays.

---

## F-2026-10-10-06 — the quake ring never drew the quakes it was built for

**Source:** operator, 2026-10-10 evening, a screenshot of Panama, asking how many days the quake ring is shown, since none was drawn in Panama ·
**Verdict:** our design; fixed in v3.2.173

The ring is kept 24 h after a quake but drawn only once counted, and counting
runs in the quake's first 3 h. v3.2.169 went live at 16:02 CEST, 20 h after
the M7.7 and 10 h after the M6.0: the log shows "[quake] watching M7.7" and
"watching M6.6", and nothing was drawn - the count was long over. Then each
of the day's three further releases restarted the agent, and a watch lived
in memory only: a restart inside a quake's first 3 h would have dropped its
count and started again from nothing.

**Applied, v3.2.173.** A PAGER yellow+ quake inside its 24 h is drawn whether
or not it was counted; one that was not is grey and dotted, and says the
agent was not running in its first 3 h (`measured: false` in `/api/silence`).
Watches are written to meta `quake_watches` whenever they change, quiet sets
included, and restored at start (those older than 24 h dropped).
`check_quake_watch.py` items 8 and 9 fail on v3.2.172.

---

## F-2026-10-15-01 — a provider call hung for fifteen minutes, twice, and the question went unanswered

**Source:** journal review of DMWGPT traffic 2026-10-08 → 15, asked for by the
operator, who had seen problems in DMWGPT's messages · **Verdict:** our fault;
fixed in v3.2.174

```
05:38:48  RX from STN131-8: what is the speed limit on rt 78 in nj
05:53:48  AI query failed: TypeError: 'NoneType' object is not subscriptable
05:57:10  RX from STN131-8: what is the speed limit on rt 78 in nj
06:12:11  AI query failed: TypeError: 'NoneType' object is not subscriptable
```

Exactly 900 s each time, and the sender heard nothing at all. Two faults of
ours, and one of the provider's that they let through:

- **No timeout of ours on the OpenAI-compatible call.** The client was built
  with a bare `httpx.Client()`, so the OpenAI library's own default applied -
  ten minutes, retried twice. Answers normally take 1-6 s (the same week's
  log: 0 to 9 s from RX to TX). The Anthropic path already had 20 s.
- **A 200 with no answer in it was read as if it had one.** `resp.choices`
  was `None`; `resp.choices[0].message.content.strip()` raised a TypeError
  that named nothing. An empty list or a `None` content would have raised an
  IndexError or AttributeError instead - three spellings of one event.
- **After the failure the question stayed filed as "waiting on the model"**,
  with an empty cached answer, for the 10 min of the dedup entry. A retry of
  the same message number in that time was swallowed as the retry the cache
  exists to absorb - for a call that had already ended.

The second question at 05:57 was asked afresh only because it came after
the 120 s text-dedup window with a new number; the radio's own retries of
the first would not have been.

**Applied, v3.2.174.** `_AI_TIMEOUT_S = 30` on both the httpx client and the
OpenAI client, `max_retries=1` - at worst about a minute. A response without
an answer raises `RuntimeError("the provider returned no answer")`. When an
ask produces nothing, its dedup entry is dropped, so a retry asks again.
`check_ai_failure.py` items 1-3 fail on v3.2.173 (timeout None, retries 2,
the three exception spellings, and a retry swallowed: provider asked once,
no reply).

**Not changed:** a failed ask still sends the station nothing. Whether a
short "the AI did not answer, try again" notice is better than silence on
air is the operator's call, not a fix.

---

## F-2026-10-15-02 — asked what SWR 2.5 means, the model gave the figures of SWR 1.5

**Source:** the same review; the operator's own questions from TA3HX-4 while
the Yaesu poster was being made · **Verdict:** a model error on arithmetic;
taken away from the model in v3.2.174

```
08:34:58  RX from TA3HX-4: What does SWR 2.5 mean?
          SWR 2.5 means about 4 percent of forward power is reflected;
          around 1.5 dB mismatch loss. Usable, but tune for lower.
08:36:55  RX from TA3HX-4: SWR 2.5 ne demek?
          SWR 2.5, ileri gucun yaklasik yuzde 4'unun yansidigi anlamina
          gelir; kayip 1.5 dB civari. ...
```

|Γ| = (2.5 − 1)/(2.5 + 1) = 0.43, so 18.4 % is reflected and the mismatch
loss is 0.88 dB. Four percent is SWR 1.5. Wrong in both languages, and it is
the example question printed on all three DMWGPT posters - the one people
copy. The 2026-10-11 answer to TA3EKM-7 was vague and not wrong.

**Applied, v3.2.174.** `_swr_answer()` answers an SWR figure before the model
is asked, like the test answer: reflected share, mismatch loss and a one-line
verdict (≤1.5 good, ≤2 acceptable, ≤3 usable but some radios cut power,
above that check the antenna first), in Turkish when the question is. Only
for questions about what a figure means or whether it is acceptable; "how do
I lower SWR 2.5", "why", "what is the SWR test procedure" still reach the
model. A first draft read every English question as Turkish - under `re.I`
the letter "İ" also matches a plain "i" - and split "0.9 --" / "dB." across
two parts; both are fixed and held by `check_ai_failure.py` item 4.

---

## F-2026-10-19-01 — the bridges' acks named the sender as their own tocall

**Source:** reading every packet builder for the APRAGT change
(aprsorg/aprs-deviceid#368, allocated 2026-10-18) · **Verdict:** inherited
code; fixed in v3.2.176

The Telegram, WhatsApp, Bluesky and Twitter bridges built the ack for a
message they had relayed as

```
TGSEND>TA3HX-7,WIDE1-1,qAR,TA3HX-10::TA3HX-7  :ack12
       ~~~~~~~ ~~~~~~~~~~~~~~~~~~~~
       tocall  the question's own path, q-construct included
```

- the sender's callsign where the destination belongs, and a path copied
from the incoming packet with another igate's q-construct in it. The e-mail
bridge's was stranger still: its source was the question's tocall
(`APDR16>TA3HX-7,...`). An ack is a message from the alias that was
addressed, and APRS-IS adds its own path: `TGSEND>APRAGT,TCPIP*::TA3HX-7
:ack12`. Whether any of these ever reached a radio is not known - the raw
feed logs hold about three days, and no bridge carried traffic in them.

**Applied, v3.2.176.** One constant, `config.TOCALL = "APRAGT"`, on every
packet the program sends - gateway answers, acks and status, the fixed
beacon (was `AP4GNT`), the bridges' messages (were `APRS`) - and every bridge
ack in the form above. `check_tocall.py` fails on v3.2.175: `config.TOCALL`
missing, eight literal tocalls, the gateway sending `APRS`, the beacon
`AP4GNT`, five malformed acks.

Seen while looking: the e-mail bridge listens on `EMAIL`, which is also the
address of the public APRS e-mail service (VE7ZIO-EM answers it). It acts
only for the operator's own callsigns, so for anyone else nothing changes;
for the operator, both may answer the same message. Not changed.

**Correction 2026-11-29:** the shared name also put third parties' mail to the
public service into the stored history; the live alias is now `DMWEM`
(F-2026-11-29-01).

---

## F-2026-10-19-02 — asked for a digipeater, the gateway said it had no data, holding 10,829 of them

**Source:** operator, from the 2026-10-15 review (a question about a nearby digipeater had gone unanswered) · **Verdict:** our rules; fixed in v3.2.177

```
2026-10-14 06:56:02  RX from STN125-1: igate near me
                     Nearest igates to you: STN181-10 44km; STN182-B 47km (own feed)
2026-10-14 06:56:20  RX from STN125-1: digipeater near me
                     Sorry, I have no live data, so no digipeater list. Check
                     aprs.fi or repeaterbook.com for nearby digis.
```

The registry classifies `/#` and `\#` as `digi` and held 10,829 of them
(2026-10-19). Around STN125-1's last position: STN183-1 34 km and STN184-10 43 km,
both heard that day; STN185-2 44 km, last heard 56 days earlier.

Two faults in `_IGATE_NEAR`: "digipeater near me" matched nothing (only
"IGATES? NEAR" had a trailing form), and "nearest digi" / "en yakin digi"
did match - and were answered with igates, under the word "igates".

**Applied, v3.2.177.** `_DIGI_NEAR` (nearest/closest/local digi…, digi…
near/around/close, en yakin / yakindaki digi…) asks the registry for type
`digi` only, and leaves out any not heard for 7 days - the registry keeps a
station forever, and a digi silent since August is no path onto the air.
None left: "No digipeater heard this week within 250km of you."
`check_digi_near.py` fails on v3.2.176 with exactly the live answer;
`check_selflookup`'s "nearest digi" case still passes.

---

## F-2026-10-20-01 — compressed log rotation lost files when rotations outran compression

**Source:** `check_feedlog` item 7 failing about one run in four on Windows
while preparing the v3.2.179 release · **Verdict:** our code; fixed in v3.2.180

`log_compress` renamed every rotated file to the same temporary name,
`packets.log.1.gz.rotating`, and compressed it in a thread of its own into
`packets.log.1.gz`. A rotation arriving before the previous compression
finished reused both names: on Windows the older copy was overwritten, on
Linux the first thread's `os.remove` deleted the newer file. The failing runs
kept `packets.log.1.gz` and `.3.gz` with `.2.gz` gone.

On the VPS a file rotates at 200 MB, about every five hours, and compresses in
seconds, so it has not happened there. Fast rotation - a small
`log_max_mb`, a busy feed - would lose data.

**Applied, v3.2.180.** `_GzipRotatingHandler` moves each rotated file to a
unique `.<ns>.rotating` name and queues it; one worker, in order, shifts the
`.gz` backups and writes the newest as `.1.gz`. `check_feedlog` item 8 writes
400 packets through rotations of about 1 KB with 6 backups and requires the
kept files to hold one gap-free run ending at the last packet: v3.2.179 fails
it 6 of 6 runs (21-36 packets kept, with gaps), v3.2.180 passes 12 of 12.

---

## F-2026-10-20-02 — AI provider defaults retired, and Puter called free

**Source:** the operator: HELP said "Puter is a completely free AI provider";
Puter gives a monthly allowance and then requires payment · **Verdict:** our
docs and defaults; fixed in v3.2.187

Checked 2026-10-20 against each provider's own documentation:

- Puter: the OpenAI-compatible endpoint the gateway uses
  (`/puterai/openai/v1`) "require[s] a paid plan; a free account gets
  `402 subscription_required`". Puter.js's user-pays model does not reach a
  server using the owner's token. The docs, template and both GUIs said free.
- Groq: `llama-3.3-70b-versatile` (gateway default) and `llama-3.1-8b-instant`
  (notes default) shut for free and developer accounts on 2026-08-16;
  replacements `openai/gpt-oss-120b` / `-20b`.
- OpenRouter: `meta-llama/llama-3.3-70b-instruct:free` is not in the model
  list (17 `:free` models on 2026-10-20). The notes sent no model at all for
  OpenRouter.
- Anthropic: `claude-3-5-haiku-20241022` retired 2026-02-19.
- OpenAI: `gpt-4o-mini` shuts 2027-01-14; `gpt-6-luna` is a reasoning model
  (effort `none` needed for `temperature`).

The replacements reason before answering and the reasoning counts against
the same output limit (40-215 tokens for an answer, 120 for a note), which
leaves an empty reply.

**Applied, v3.2.187.** One provider table in `config.py` for the gateway and
the notes; Google Gemini (`gemini-flash-latest`; free tier, content used by
Google to improve its products) is the default provider; per provider the
output limit under its own name and the reasoning switch
(`ai_request_params`). HELP, README and the template state each provider's
free terms with the date. `check_ai_providers.py` records what is sent to a
local server: v3.2.186 fails it 22 ways. Not live-tested: no Gemini, Groq,
OpenRouter, OpenAI or Anthropic key was available; the VPS runs DeepSeek,
whose request is unchanged.

**Live, v3.2.188** (a free-tier Gemini key from the operator, 2026-10-20). `gemini-flash-latest` with effort `low` thought ~900 tokens, took 22-90 s and gave 503 (overloaded) on 2 of 3 calls; effort `minimal` and `none` are rejected (400) for Flash. `gemini-3.5-flash-lite` without an effort does not think: 4-17 s, 3 of 3; effort `low` makes it think 290-350 tokens. Default changed to Flash-Lite, no effort for Lite models. Through the gateway: three answers (one part, three parts, Turkish two parts) in 15-44 s, the 44 s one after the 30 s timeout and its retry; a station note returned valid JSON in 16 s. The notes' 20 s timeout is now 45 s.

---

## F-2026-10-20-03 — the repeater monitor watches callsigns, not repeaters

**Source:** the operator, after the landing page described it as "says when a repeater goes quiet", doubting it · **Verdict:** docs overstated it; the
landing card was withdrawn the same day; code unchanged

Read from the code (`StationDB.load_repeater_db`, `ingest`, `check_transitions`,
`StationRecord.update_from_db`, `_monitor_loop`) and measured on the live
registry 2026-10-20:

- A station is matched to the repeater database by its callsign **without
  SSID** (`_repeater_index[base]`, first entry wins). The monitor reports a
  matched station whose APRS packets stop (past `OFFLINE_THRESHOLD` of its
  type: repeater 24 h, digi/igate 2 h, weather 6 h, else 4 h) or resume. A
  repeater that sends no APRS is never seen; its voice traffic never is.
- The Turkey Repeaters DB has 574 records under 77 distinct base callsigns
  (club callsigns own several). 32 of the 77 were ever heard on APRS, as 71
  station records; only 9 of those carry a repeater symbol - the rest are
  the clubs' digis (28), weather stations (4), an igate, cars, walkers.
- `update_from_db` treats the DB as authoritative: a matched club weather
  station or igate takes the repeater's lat/lon, frequency and tone - it
  would move on the map to the repeater site.
- `prev_online` lives in memory: the first check after a start only records.
- On the VPS `repeater_db_path` is empty, so neither enrichment nor the
  monitor runs (0 ONLINE/OFFLINE lines in 30 days of journal).

README, HELP and the landing page had said it "detects when DB-matched
repeaters go offline". **Applied:** README and HELP now say what it does and
does not watch; the landing card became the quake ring. **Not applied:** a
fix (NEXT 22).

**Applied, v3.2.189** (2026-10-21): `StationDB._db_entry` - a listing with an
SSID matches that callsign only, one without matches only a station whose own
symbol is a repeater; matching runs after the packet is parsed, so the symbol
is known. `update_from_db` keeps a beaconed position and no longer forces the
type to repeater. `check_repeater_match.py` fails on v3.2.188 eleven ways
(the club weather station matched, moved and retyped; the monitor would name
five stations where two are repeaters).

---

## F-2026-10-21-01 — AI station analysis: one name in six is a callsign, and "null" is stored

**Source:** checking the landing page's feature cards against the code, at the
operator's request · **Verdict:** works; output quality lower than the docs
imply; landing wording corrected, code unchanged

Live registry 2026-10-21 (`station_ai` on, every 6 h, 10 a batch; its lines
go to the panel log, not the journal - 0 in 30 days there, which looked like
"not running"): 5,076 stations analysed, 688 with an organisation, 4,031 with
a description.

- 112 of the 688 organisations (16 %) are only a callsign (`STN067`, `STN188`);
  others are devices or software (`ESP8266`, `kxyTrack`) or the station's
  function (`Aprs Igate & Digipeater`).
- 16 organisations and 22 descriptions are the text `null`: the model
  answered the string "null" and `_analyze_one` stores whatever is not
  falsy. The Stations tab shows it as "null".
- Some descriptions copy the comment verbatim (telemetry in Chinese).

Also checked the same day, holding: the still-missing list sorts by time since
last heard and drops a station only when heard (or gone from the registry);
a live evidence bundle (QE38, 144 fields) carries no key, config or path -
`no_local_path` is the RF-path flag; it names the note's provider and model.
One wording fix there: stations join the list when the alert opens, not when
it clears.

**Applied, v3.2.189:** `clean_ai_org` / `clean_ai_description` drop "null",
"none" and similar, and an organisation that is only a callsign, both for a
new answer and on load from SQLite, so stored rows are fixed by the next
save. Device and software names (`ESP8266`) are not filtered - no rule for
them without guessing. `check_repeater_match` item 6.

---

## F-2026-10-26-01 — the Telegram bridge relayed anyone's message under the operator's callsign

**Source:** reading the bridges for the operator's plan to make them person to person · **Verdict:** our code; fixed in v3.2.191

`Telegram._check_updates` relayed every message the bot received to APRS-IS
as `from_callsign` (the operator's call, SSID 6). It never compared the
message's chat with the configured `chat_id`; a Telegram bot is found by its
name, so anyone could have sent APRS messages under the operator's callsign.
No history shows whether it happened: the bridge's lines go to the panel log,
and the Messages store keeps only APRS and AI traffic.

KEGM Amatör Telsizcilik Sınav ve Belgelendirme Yönetmeliği (RG 27482, latest
amendment RG 27852 of 2011), Md.23/1 - read from mevzuat.gov.tr 2026-10-26 -
forbids (c) communicating with persons who hold no amateur licence, except in
disaster/emergency traffic and training, (f) letting third parties use one's
call sign, (g) communicating without identifying oneself. Md.24 cancels the
licence and call sign for a breach of Md.23.

**Applied, v3.2.191.** Only the configured chat is relayed; any other chat is
logged as ignored. `check_telegram_inbound.py` fails on v3.2.190 (a stranger
and a group relayed under TA3HX-6).

---

## F-2026-10-27-01 — "which services are open?" went to a model that cannot know

**Source:** the operator, asking that DMWGPT say which services are open when asked · **Verdict:** our code; fixed in v3.2.194

Measured against v3.2.193: "hangi servisler acik", "what services are
available", "servisler" and "telegram var mi" matched none of the gateway's
fixed answers and went to the model. The model is told nothing about this
server's bridges (Telegram, Bluesky, e-mail), so it could only guess - the
same failure HELP was written in code to avoid. HELP itself did not mention
the bridges, and with `extra_sms = 2` on the VPS it already filled its three
parts (159/162 characters of 188), so a list could not simply be appended.

**Applied, v3.2.194.** `SERVICES` / `SERVIS` and the narrow question forms
above are answered by the code from the running config: each enabled bridge
with its alias, whether it is open to the asker (their call in its
`allowed_senders`, or Telegram with `allow_links`) or to listed calls only,
and which bridges are off. Same ten-minute repeat rule as HELP. HELP ends
"Bridges: SERVICES" when a bridge is on (fits the three parts); the model is
told it cannot pass messages to other networks and to point to SERVICES.
`check_services_answer.py` fails on v3.2.193 (8 items).

---

## F-2026-10-27-02 — message text could carry "{", which starts the message number

**Source:** a comparison of the message code with APRS 1.2 (wb2osz/aprsspec,
APRS12c.pdf, "Messages"), done for the operator in a side session ·
**Verdict:** our code; fixed in v3.2.196

APRS 1.2: the message text "may contain any printable ASCII or UTF-8
characters except { which indicates start of Message Identifier". Every
builder of a message packet - the gateway's replies, the Telegram, WhatsApp
and IMAP bridges, the e-mail bridge's replies - put the text on air as
written, so a model answer or a bridged user's "hi {1} there" went out as
`:hi {1} there{7` and a receiver takes "1} there{7" for the message number.
Not seen live: the journal since 2026-09-01 has no sent message with a brace.

**Applied, v3.2.196.** `config.aprs_message_text()` in all five builders:
`{` becomes `(`, and `}` (allowed) becomes `)` so a pair still reads as one.
`check_message_brace.py` fails on v3.2.195 (6 of 6 paths).

**Not done, unverified:** the 1.0 spec is remembered as also excluding `|`
and `~` from message text; APRS12c does not, and aprs.org (APRS101.PDF,
aprs11.html) answered 403 on 2026-10-27, so it was not checked. Incoming
reply-acks (`{12}AB`) are acked as `ack12`; APRS 1.2 shows `ack12}AB` -
common clients match the number, left as is.

---

## F-2026-10-27-03 — Telegram linking was open, and nothing said which bot

**Source:** the operator, 2026-10-27, trying to link from Telegram ·
**Verdict:** our gap; fixed in v3.2.197 and on aprsagent.com

With links open, SERVICES answered "TGSEND Telegram (/bagla)" and the
landing page said "/link CALL in the bot" - neither named the bot. The
operator, the one person who knew it, sent /start and /unlink to a
third-party ID bot (the "@userinfobot" of the setup docs, which is only for
finding the owner's chat_id). A stranger had no way to find
`@APRSAgent_bot` at all.

**Applied, v3.2.197.** The Telegram bridge asks getMe at start (and after a
good poll while it has no name) and the gateway's SERVICES names
`@<bot>` beside /bagla - /link. The live answer still fits three parts in
both languages. The landing's bridges line and privacy section 04 name the
bot. `check_services_answer` items 9-10 fail on v3.2.196.

---

## F-2026-10-27-04 — the bridges carried a radio's ack on as a message

**Source:** the operator's e-mail round trip, 2026-10-27 16:26 ·
**Verdict:** our bug; fixed in v3.2.203

The journal showed `[smtp] message from TA3HX-7 has no email+content
format: ''` seven seconds after the EMAIL alias sent the link code. The
packet was the Anytone's `:EMAIL    :ack2` - the ack of that reply.
aprslib parses an ack as format "message" with `response` "ack", a
`msgNo` and no `message_text`, and every bridge checked only the format.

For the operator it was only a log line. For anyone else it was worse, by
`check_bridge_acks` on v3.2.202:

- e-mail: a linked amateur's ack fell to "own text to own address" - an
  empty mail per ack, and every LINK/limit reply the alias sends draws one;
  it also spent the hourly allowance
- Telegram: the ack of each message the bot put on air (from_callsign is
  an accepted recipient) went to the chat as an empty message - 12 of 12
  in the check; not yet seen live (no ack to TA3HX-6 in the packet log)
- Bluesky, Twitter, WhatsApp: an operator's ack posted an empty post
- all five returned an ack for the ack

**Applied, v3.2.203.** Each bridge returns before anything else when the
packet has a `response`. The gateway already handled acks on its own path
and is unchanged. `check_bridge_acks.py` fails on v3.2.202 (7 items).

---

## F-2026-10-27-05 — mail to one's own call cannot reach the radio

**Source:** the operator's round trip, 2026-10-27 18:50-20:05 ·
**Verdict:** our design gap; fixed in v3.2.204

A mail from the operator's linked address to `ta3hx-7@aprsagent.com` passed
DMARC and the link and went to APRS-IS at 18:50:31 as
`TA3HX-7>APRAGT::TA3HX-7` - and never reached the Anytone. aprs-is.net
"IGate Details" (read 2026-10-27) gates a message to RF only if the
receiving station was heard on RF recently **and the sending station was
not**. Mail goes out under the linked call; to one's own call, sender and
addressee are the same radio, so whenever the igate can reach it, it will
not gate it. (At 18:50 TA3HX-7 had not been heard for over two hours either,
outside YAAC's 80 min.)

The same rule can stop a linked amateur's mail to a nearby friend whose igate
also hears the linked call, and the Telegram bridge's linked messages, which
go out the same way. Not changed: those senders should be their own calls.

The same test showed the operator's own path dropping in silence: `TEST`,
then an address alone, to EMAIL each logged "no email+content format" and
answered nothing, with no ack.

**Applied, v3.2.204.** Inbound mail whose linked call equals the addressed
call goes out from the IMAP `from_callsign` (EMAIL-5 on the VPS) with "mail: "
opening the text. The operator's malformed EMAIL message is answered
"Bicim/Format: adres@ornek.com metin" and acked. `check_email_inbound`
items 14-15 fail on v3.2.203. **Not yet seen on air:** needs a mail to the
own call while an IS->RF igate hears the radio.

**Seen on air, 2026-10-27 20:43:** a mail from the linked address to the own
call went out at 20:43:02 from EMAIL-5, and the Anytone acked it eight seconds
later through YAAC (`TA3HX-7>...,qAR,TA3HX-10::EMAIL-5  :ack2`).

---

## F-2026-10-31-01 — `Origin: null` passed the same-origin guard

**Source:** an outside review of web_gui.py v3.2.205, pasted by the operator
and checked against the code before anything changed ·
**Verdict:** our bug; fixed in v3.2.206

`_same_origin_only` refused a state-changing request whose Origin named
another host, but tested `if src and src not in allowed`.
`urlsplit("null").netloc` is `""`, so `Origin: null` - what a sandboxed frame
sends - was read as no Origin at all and let through to `/api/stop`,
`/api/config` and the rest. aiohttp reads the body as JSON whatever the
Content-Type, so a `text/plain` form POST needs no preflight.

Where it mattered most: a local install (Windows, Docker) serves the admin
panel on 127.0.0.1:8080 with no login, and this check is the only thing
between it and any page the operator opens. On the VPS the panel sits behind
Apache form auth; its session cookie carries no SameSite attribute, so the
browser's default decides. Not reproduced in a browser - read from the code
and the headers.

**Applied, v3.2.206.** An Origin header that names no host is refused like a
foreign one. Requests with no Origin (the WhatsApp webhook) are unaffected.
`check_web_guards` item 1 fails on v3.2.205.

---

## F-2026-10-31-02 — one exception could empty the still-off-the-air list

**Source:** the same review · **Verdict:** our bug, never seen live; fixed in
v3.2.206

The silence loop pruned the missing list with `state = {}` when
`silence_state()` raised. `_heard_again(None)` is True on purpose - a station
gone from the registry leaves the list - so an empty answer removed every
entry (1,718 on 2026-10-31) and logged a "back on the air" for each, and the
next checkpoint made it permanent: F-35's false returns by another road.

**Applied, v3.2.206.** The pruning is `AgentManager._prune_missing()`; when
`silence_state()` raises it logs "missing list not checked" and removes
nothing. `check_web_guards` item 2 fails on v3.2.205, and again with the guard
reverted inside the new method.

---

## F-2026-10-31-03 — a young gate's "would still be flagged" used 3x the mean only

**Source:** the same review · **Verdict:** our bug; fixed in v3.2.206

`_prop_vs_baseline` answered "would this link be flagged if the gate were
established" against `3 * ema`. The rule an established gate is held to is
`max(3*mean, mean + 4*sigma)` (`station_db._ingest_prop_link`, F-2026-08-13-21).
On a young gate with a wide spread the sigma term decides: mean 300 km,
sigma 400 km, a 1000 km link - 3x says 900 km and "clears that bar and would
still be flagged"; the real bar is 1900 km and it would not.

**Applied, v3.2.206.** The counterfactual uses the flag-time sigma (the
baseline's when the link predates it) and the reading names both terms.
`check_web_guards` item 3 fails on v3.2.205.

---

## F-2026-10-31-04 — three small faults from the same review

**Verdict:** ours; fixed in v3.2.206 (`check_web_guards` items 4-6, each
failing on v3.2.205)

- Monitor notifications by mail: an `smtp_server` without a port gave an
  empty host, and smtplib failed with "please run connect() first" (the
  review said it would reach localhost:587; it connects to nothing).
  `smtp_ext` already refused the same value with a clear line; now this
  path does too.
- `/api/missing` iterated `mgr._missing` on the web loop while the agent
  thread deletes from it, and `_grid_status` iterated `_quake_watches` while
  `_quake_watch_scan` changes it in the executor: an occasional
  "dictionary changed size during iteration". Both iterate a snapshot.
- `_quake_watches_load`: one entry whose `ts` was not a number raised out of
  the loop and no watch was restored. It is skipped.

---

## F-2026-10-31-05 — a station that falls silent while its cell alerts never reaches the missing list

**Source:** the same review; measured on the VPS 2026-10-31 ·
**Verdict:** design gap, not changed - waiting for the operator

The comment on `_missing` says it holds stations that crossed their threshold
"while their cell was alerting"; the code adds a cell's `silent_calls` only
in the scan where the episode opens. One falling silent later in the same
episode is never added, and if the cell drops below the rule it leaves the
map with nothing anywhere.

Measured:

- **Live, `/api/silence` against `/api/missing`:** 4 alerting cells, 18 silent stations, 4 of them not on the
  list (FF96 1, JN27 2, KP23 1).
- **`silence_history`, 7 days** (read-only): 951 alerting episodes, keyed by
  cell and `since`. 5,848 stations were silent in an episode's first alerting
  snapshot; 461 more fell silent later in the same episode (+7.9 %, in 254
  episodes). Most of the big ones repeat - JN72 three nights running.

An upper bound: the first alerting snapshot can precede the scan where the
episode opens (the confirm delay), so some of the 461 were added. Adding them
grows the list by up to about 460 entries a week, against 1,718 now; entries
still leave only when heard. No code written.

**Applied, v3.2.207, the operator's decision the same day.** Every scan adds
the silent stations of each alerting cell whose episode is open
(`AgentManager._note_missing`), keeping an entry's first date; a cell still
in its confirm delay adds nobody. `check_web_guards` item 7 fails on
v3.2.206 and with the method emptied.

---

## F-2026-10-31-06 — a start can hang connecting to APRS-IS, and the updater reads it as a bad release

**Source:** the v3.2.204 and v3.2.206 deploys, 2026-10-27 20:18 and
2026-10-31 07:02 (journal times) · **Verdict:** our gap; not changed

Twice the updater rolled a release back with "packets 0 -> 0 in 60 s". In
both journals the new process logged `[aprs-is] login callsign: TA3HX-5` and
then nothing from the connection: no beacon, no status, no Telegram poll
start. The beacon's queue is set only after `asyncio.open_connection()`
returns (aprs_connection.py:140-150), and the healthy starts log the beacon in
the same second as the login line. So both times the process was still inside
`open_connection(server, port)` - `rotate.aprs2.net` had handed it a server
that did not answer - and that call has no timeout; the 120 s
`READ_TIMEOUT_S` guards only reads after it. The rollback, connecting afresh,
was on the air at once both times.

The releases were not at fault: v3.2.204 went live unchanged on the second
try. The cost is a release held back until someone clears the tag from
`/var/lib/aprs-update.bad-tags`, and on any start, up to the kernel's TCP
connect timeout (about two minutes) off the air. The fix would be a deadline
on the connect so the next rotate answer is tried; not written yet.

**Applied, v3.2.207.** The next address is started 5 s after the last
(`happy_eyeballs_delay`), the whole connect ends at 30 s and is retried with a
fresh lookup, and "no answer from SERVER:PORT" goes to the journal as well.
v3.2.206 went live on its second start (07:33:43, beacon the same second).
`check_connect_timeout` fails on v3.2.206 (4 items). Measured from this
machine: rotate.aprs2.net answered in 0.45 s; 10.255.255.1 was given up at a
3 s deadline.

---

## F-2026-11-01-01 — compound questions measured: none from outside users, so F-2026-09-10-03 stays a limit

**Source:** the agent's journal on the VPS, every `[ai-gateway] RX from` line
with its `AI response:` (2026-08-21, the journal's start, to 2026-11-01; the
last question arrived 2026-10-25) · **Verdict:** not worth building; NEXT 4
closed

F-2026-09-10-03 left the fix waiting on a measurement: how often a message to
DMWGPT asks two things that different stages of the chain would answer. The
journal holds 116 questions from 25 base callsigns, each read by hand:

| from | questions | compound |
|---|---|---|
| the operator's own stations | 24 | 2 - the same test, "Time, date and my location?", 2026-09-10 |
| a second test radio and the QRX bot | 8 | 0 |
| everyone else | 84 | **0** |

People ask one thing per message and send the next as a second message (a
train question then a car question; nearest igate then nearest digipeater).
The chain answers that use correctly as it stands. "Time and date" in one
message is one stage, not two. With no demand, whether two topics fit in 186
characters was not measured either.

So the design F-2026-09-10-03 describes - collect every deterministic fact,
ask the model only about the rest, join them without the model rewording a
fact - would be built for a test question. The limit stays as recorded: a
compound question gets the first matching stage's answer only.

Two other faults visible in the same 116 were already fixed: "Tell me a joke
about the weather" got a temperature reading (the joke guard before
`_wx_lookup`), and "digipeater near me" got "no live data" (its own stage,
`_DIGI_TYPES`).

---

## F-2026-11-01-02 — hazard correlation re-measured by episode: above chance, about 2x

**Source:** `silence_history` and `hazard_history` from three databases on the
VPS, opened read-only and merged on their keys: the live file (2026-10-18 to
11-01), the nightly backup of 2026-10-27 (10-13 to 10-27) and the pre-restore
copy of 2026-09-27 (09-13 to 09-27) - **33 days**, overlapping the
AUDIT-2026-09-15 §4a window by two · **Verdict:** shown as a candidate,
decides nothing

AUDIT-2026-09-15 §4a found warnings beside silences above chance and too few
episodes to decide, and noted the 14-day retention would never let the table
ripen. The backups already held two more fortnights, so the re-measurement
needed no code.

Same join as the audit: a silence snapshot and a warning share a 4-character
square (the warning's square is its office's own beacon position) and lie
within 2 h. Episodes are one square's snapshots less than 6 h apart; an
episode matches when a warning falls between its first snapshot - 2 h and its
last + 2 h.

| window | episodes matched (130, in 22 squares) |
|---|---|
| **as recorded** | **13 (10.0 %)** |
| shifted +/-24 h | 6 and 6 (4.6 %) |
| shifted +/-72 h | 6 and 7 (4.6-5.4 %) |
| shifted +/-7 days | 4 and 4 (3.1 %) |

The real window beats every control by about two times, the same direction as
the audit's six episodes on a mostly independent sample. The matches are
storm and flood products (severe thunderstorm/weather 7, flood 5), which can
cut mains power. Counted by snapshot instead, the gap shrinks to 4.5 % against
1.3-4.1 %: one 22-snapshot Arizona episode carried the audit's 8.2 %, so the
episode is the unit to read. Thirteen is still small, the controls are not
independent of one another, and about half of the 13 is what chance gives.

**Applied, v3.3.3.** A silence cell names such warnings the way it names a
quake, as a candidate: the map popup (⛈ line, tooltip with the caveat), the
evidence file (`hazards` with `offset_s`, the window under `detection`, a
caveat), the AI-note prompt and both Telegram formats. Same square, and from
2 h before the cell's `since` on - the measured window, nothing wider. The
warnings are kept in memory by square for a week, refilled from the table at
start; an evidence snapshot older than that says `null`, not `[]`. Silence
detection is unchanged. `check_hazard_near` fails on v3.3.2 (no helper) and
on four mutations of the new code: no refill, unbounded window, no ageing,
Telegram without the line.

## F-2026-11-02-01 — the card builder and the 404 page took the device's dark setting

**Seen, 2026-11-02 (the operator):** aprsagent.com in its light theme; the
"status card" link opened map.aprsagent.com/embed/ dark. Measured in the
browser with the device in dark mode and no stored choice, every page linked
from aprsagent.com: the landing page, help, privacy and 404 on aprsagent.com,
the map, and the four tool sites (repeaters, coax, sinav, contacts) open
light, and the aprsagent.com pages follow a stored "dark". Two did not: the
builder (`/embed/`, v3.3.6) and the public app's HTML 404 page (v3.2.174) -
both had `@media (prefers-color-scheme:dark)`, which the family standard
(1.3) does not read: light unless the visitor chose dark, kept in
localStorage "theme".

**Applied, v3.3.8.** Both set `data-theme` before first paint from
localStorage "theme" - the map's own key on that host, so they follow the
map - with the dark colours under `:root[data-theme="dark"]`; the builder
has the family's theme button. The embed cards are unchanged: without
`?theme=` they follow the reader's device on purpose, an option the builder
offers. A choice made on aprsagent.com does not reach map.aprsagent.com
(another origin), as with the tool sites. `check_family_theme` fails on
v3.3.7 (11 items) and on four mutations: no button, no default light, the
media query back, a button that does not store the choice.

## F-2026-11-11-01 — the model denied the rate limit, and a refusal was transmitted four times

**Seen, 2026-11-10 22:35-23:28 UTC+1 (journal and the operator's log):**
STN214 asked from two radios, -1 and -5. The limit on the VPS is 5
questions, then one every 6 minutes (`rate_burst = 5`, `rate_refill_s = 360`).

- Asked "how many questions may i ask you ?", the model answered "Ask as many
  as you like; no fixed limit." Asked "why you ask me to wait ?", it answered
  "I didn't ask you to wait ... Possibly a delayed or duplicated packet from
  the gateway", and the same again at 23:26. The notice "Too many questions -
  please wait N min" is sent by the code: it was never in the model's
  history, and its rules said nothing of a limit.
- STN214-5 acked nothing that night. Its answer and its notice were each
  resent three times (40/60/120 s): the notice went out four times, which is
  the hammering transmitter `_allow_rate` is written to avoid.
- After STN214-1 was told, STN214-5 ("H" at 22:53) met silence: the bucket is
  the base callsign's, and so was "told".

The wait figures in the notices (3, 1, 3, 4, 4, 1 min) were right for a
6-minute refill. The limit itself is not changed.

**Applied, v3.3.9.** A refusal (rate notice, daily notice, "AI did not
answer") goes out once, not resent; answers still are. "Told" is per full
callsign. A question about the limit - "how many questions", "why ... wait",
the notice quoted back, Turkish "kac soru", "neden ... bekle" - is answered by
the code before the limiter, with the configured numbers and this station's
wait, once per 10 min, spending no token. A sent notice joins the station's
history, and the model's rules state the limit and the notice and forbid
denying a message or inventing a cause. `check_rate_talk` fails on v3.3.8
(15 items) and on five mutations: the notice resent, "told" per base, no
history entry, no notice in the rules, a token spent by the limit answer.

Not addressed: the model's two T2LT answers disagreed ("choke at base", then
"no extra choke needed"); that is the model's quality, not this code.

## F-2026-11-14-01 — one question, about 40 transmissions: replays and resends multiplied

**Seen, 2026-11-13 20:46-20:53 UTC+1 (journal and the operator's log):**
STN204-3 asked "Co to jest APRS?" once. The answer was 3 parts. Its radio sent
the question three more times (20:46:57, 20:47:33, 20:48:24).

- Only the first copy was acked. A copy that dedup recognised returned before
  the ack, so the radio never heard an ack and kept asking.
- Every copy replayed the whole answer with fresh message numbers. Each replay
  got its own resends (40/60/120 s, since v3.2.138) on top of the first
  answer's, which were still running. The journal shows message numbers
  60000-60012 for one question, and about 40 packets to STN204-3 in seven
  minutes. STN204-3 acked parts as they arrived, so most of these were
  copies of parts it already had.
- STN204-3 sent QRT at 20:49:40. Eleven resends followed it, the last at
  20:53:25.
- STN214-5 acked nothing on 2026-11-10 or 2026-11-13. Each answer to it went
  out four times ("Hello. How can I help?" at 21:12, 21:13, 21:14, 21:16).

**Why the checks did not see it.** `check_resend` sends one answer and no
repeat. `check_replay` moves a fake clock by minutes between repeats, but the
resend tasks sleep in real time. In that check they never fired, so the
replay and resend paths were never seen together. v3.3.9 changed this send
path (refusals not resent) without looking at what a repeat does to it.

**Applied, v3.3.10.**

- Every copy of a numbered message is acked.
- A repeat that arrives while the answer's resends are still running starts
  no replay; the resends are the replay.
- A sign-off (QRT, 73, tnx, bye) stops the resends of the earlier answer. A
  new question does not, because it may be typed before the answer is read.
- A station whose last answer drew no ack for any part gets the next ones
  without resends for 6 h, or until it acks anything. A re-ask still gets a
  replay.
- A ceiling under all of this: past 24 packets to one station in 5 min,
  nothing more is resent to it. A fresh answer's first transmission still
  goes.

`check_resend_storm` fails on v3.3.9 (60 transmissions for one question
against a budget of 12, one ack for four copies, 9 resends after QRT, a silent
station resent to) and on three mutations: no pending test, no no-ack hold,
no ceiling. `check_replay` now runs with resends off, and says why.

**Addendum, same day:** CI was red on v3.3.10. `check_context` case 4 (STN118-9, the same question four times) has the same fake-clock shape as `check_replay`. It was not run locally because the related checks were picked by name. It now runs that case with resends off. Before a change to the gateway's send path, grep `tools/` for `replay` and `_clock`, not only for the names.

Cost: a station that does ack, but whose whole answer was lost once, loses
resends for the next 6 h until its next ack. It still gets a replay when it
asks again.

## F-2026-11-15-01 — "(own feed)" read as a fact about the last igate

**Seen, 2026-11-14/15 (operator's log):** STN125 asked "igate near me" three
times and was sent "Nearest igates to you: STN199-A 5km; STN199-B 5km (own
feed)". The answers were right. Each went out as one packet and was acked
within 7 s, and no model was called. But the tag
sat beside STN199-B and reads as "STN199-B gates only its own feed". It meant
that the list comes from this gateway's own feed (F-2026-09-27-01).

**Applied, v3.3.11.** The short form leads with the tag: "Per my feed,
nearest igates to you: ...". Here that is 62 characters, still one packet.
The full form ("... My own feed only.") is unchanged. `check_lookup` fails on
v3.3.10 (2 items: no leading tag, tag trailing a callsign).

Cost: the prefix is 2 characters longer than the old suffix. A listing of
52-53 characters now takes the full form, which is two packets.

---

## F-2026-11-18-01 — the monitor loop died on a registry walk, eight times in two weeks

**Seen, audit 2026-11-18:** `[monitor] LOOP DIED: RuntimeError: dictionary
changed size during iteration` on 2026-11-05, 11-07 (twice), 11-08, 11-13,
11-14, 11-16 and 11-18. The supervisor restarted it each time after 5-10 s,
so no transition was lost for long, but each was a traceback in the journal
and a gap in the monitor.

**Why:** `check_transitions` walked `StationDB._stations` on the web loop
while the agent thread, which runs its own event loop, added stations to it.
The same class was fixed for `/api/missing` in F-2026-10-31-04 and for
`save_sqlite` long before. Five more walks had the same shape:
`get_unanalyzed`, `get_all`, `nearest_wx`, `nearest_of_type` and the
enrichment pass in `load_repeater_db`.

**Applied, v3.3.13.** All six iterate `list(self._stations.values())`, one
C-level copy, atomic under the GIL. None is left in `station_db.py`.
`check_registry_snapshot` makes the race deterministic: every record read
adds a new one, as the agent thread would. It fails on v3.3.12 for all six.

Cost: one list of references per walk, about 3 MB at 419,000 stations.

---

## F-2026-11-18-02 — the minute flush rewrote all 419,192 stations

**Measured, audit 2026-11-18:** the `stations` table held 419,192 rows,
against 302,658 on 2026-10-08. `save_sqlite` ran every minute and wrote every
row with `INSERT OR REPLACE`. At 252,427 rows it held the write lock for
10-18 s (F-2026-09-15-01); the work grows with the registry, not with the
traffic. The agent averaged about 20 % CPU over 3.5 days, against 6.7 % at a
single sample on 2026-10-08. A live profile was not taken, so how much of that
is the flush is an inference.

**Applied, v3.3.13.** A record carries an `unsaved` mark, not persisted. A
packet sets it, and the flush clears it before reading the fields, so a
packet landing in between makes the record go again next minute. The minute
flush writes only marked records. Every 60th flush, and the one at
shutdown, writes everything, so a change made outside a packet (an AI note,
a geocoded city, a value cleaned at load) is never more than an hour from
disk. Records loaded from disk start unmarked.

Locally, at 419,000 rows: full flush 5.8-6.2 s, incremental (5,238 rows)
1.35 s, most of it the walk itself. **On the server**, on an online-backup
copy of the live database (419,218 stations), with the venv312 interpreter:
full flush **15.4 s**, incremental (5,241 rows) **0.67 s**. The minute's
write work is about 23 times smaller, and so is the write lock it holds.

`check_registry_flush` fails on v3.3.12 four ways: 300 rows written for two
stations heard, 300 with nothing heard, 300 after a load, and no hourly full
flush in the persist loop. It also fails on a mutation that drops the mark
from `update_from_parsed`.

Cost: after a crash (not a stop), up to an hour of changes made outside a
packet is lost. In practice that means AI notes, which get redone.

---

## F-2026-11-19-01 — every station stayed where it was first heard

**Seen, 2026-11-19 (operator):** the map put the LoRa tracker TA3HX-8 at
home in Karsiyaka. Its last 92 position packets over 18 h all put it at
38.396 N 26.749 E, within 300 m of one another and 31 km west, beside the
TA3HX-11 igate. Home is where it was first heard, on 2026-09-24.

**Why:** since v2.7.0 `update_from_parsed` wrote lat, lon and locator only
when they were still empty. The comment called this "prefer DB coordinates",
but it applied to every station, and the registry survives restarts. So every
station kept the first position it was ever heard at:

- a tracker stayed at home;
- a first position misread at the parser, before the checks of
  F-2026-10-10-03, stayed on the wrong continent;
- the propagation check compared each new position with that first one, so a
  station that had moved once was a "jump" on every packet after it.

**Measured on the live feed, 2026-11-19.** The current packet log (716,977
lines, 43,003 stations with a position) was set against the registry:

- 3,016 stations were more than 1 km from where they transmit from.
- 1,021 were in a different 4-character square.
- Of 28,804 silence sensors (fixed symbols), 493 were in the wrong square
  and 147 were more than 1,000 km off. For example, STN215-10 (Paraguay) was
  in LL85, STN200 (USA) in OL63, and STN027-N (Missouri) in NM58 in China,
  stored with the wrong sign of longitude.

**Silence, tested before the change.** `silence_cells()` was run on an online
copy of the live database, first as stored and then with the latest
positions applied. Cells meeting the threshold went from 53 to 51; 4 appeared
and 6 went:

- **Went:** NM58 in China was three US stations misplaced there.
- **Appeared:** HI24 and NJ97 gained stations that really are there.
- **JJ01** (1 N 1 E, open sea) appeared because heard stations left it. The
  silent ones remain at a stored 1.0/1.0, a placeholder `_plausible` does not
  catch. They are long silent and not this change's doing.

Mobile symbols were already excluded from silence, so a tracker moving
changes nothing there.

**Applied, v3.3.14.** A station without a repeater-database match takes each
packet's position; lat, lon and locator move together, because the parser
sets them together. A matched station keeps its position. A packet without a
position moves nothing. `check_position_update` fails on v3.3.13 four ways
(the tracker stays, the locator stays, the propagation check compares against
the first position, a load restores it). It also fails on a mutation that
lets matched stations move.

Cost: 84 of 34,597 fixed-symbol stations alternate between two squares in the
same log. Most are object names sent by more than one station ("Hospital",
"146.850"). They used to sit in their first square and now follow each
packet. Each is heard as it moves, so it is never counted silent in the
square it left; that square's baseline drops by one.

Not changed: the comment is still kept from the first packet that had one.
TA3HX-8's stored comment is a telemetry definition (`:TA3HX-8  :EQNS...`),
which the parser read as a comment.

---

## F-2026-11-21-01 — a question that never reached the feed

**Seen, 2026-11-21 (operator, from aprs.fi):** STN187 sent "Are you working"
to DMWGPT four times, 03:43:55-03:51:59 CET, from an internet client
(`TCPIP*,qAC`, entering at T2GREECE and T2PRT). DMWGPT did not answer.

**Measured.** None of the four is in `packets.log`, the message history or
the journal. aprs.fi's raw list for the same callsign gives the reason. Every
packet from the bare callsign STN187 between 03:34 and 05:00 is missing from
our feed. That is the five-minute weather reports through AMBCWOP-2 as well
as the messages. The feed was not deaf: about 4,600 packets a minute arrived,
including STN187-10's through the same T2PRT. The agent had connected at
03:31 after the host's reboot. The feed broke for 41 s at 05:01:42, and
STN187's packets were back from 05:05. Since 2026-11-15 aprs.fi lists no other
message to DMWGPT, so nothing else was lost.

**Verdict:** not ours to fix in code. The full-feed connection (port 10152)
carried everything except one source for 90 minutes; the server's side is
not visible from here. It does show the single point of failure: a question
reaches DMWGPT only if the one upstream server's full feed carries it.

Nothing applied. A second, filtered connection (port 14580,
`filter g/DMWGPT`) is offered to the operator as redundancy (NEXT).

**Addendum, 2026-11-21 — applied in v3.3.15** (the operator chose it). Beside
the full feed a second connection asks a server on port 14580 for messages
to the gateway only: `filter g/DMWGPT*` (SSIDs and trigger aliases
included), passcode -1, so it is receive-only and never sends. It avoids the
main feed's server; rotate.aprs2.net answers with another one more often
than not. Whichever copy of a message arrives first is dispatched and the
other is dropped, keyed on source and message text without the path - the
gateway acks every copy it is handed, so a message from both feeds would
otherwise be acked twice. Its answers go out on the main connection. A
message only the side feed delivered is logged as
`[side-feed] the main feed never delivered ...` two minutes later; that count
says whether the second connection is worth keeping. A live aprsc accepted
the login the same day (`logresp DMWGPT unverified, server T2IRELAND`).
Check: `check_side_feed`, seen failing on v3.3.14 and on two mutations (no
cross-feed dedup; a passcode on the side login).

**Addendum, 2026-11-21 — v3.3.15 settled for the main feed's server; fixed
in v3.3.16.** The first deploy's journal: the side feed met the main feed's
server four times in a row and, as written, took it on the fourth -
rotate.aprs2.net's answer comes back in the same order while the resolver
caches it, and asyncio tries the first address first. It also filtered
`g/DMW*/DMWGPT*`: the trigger alias DMW with a trailing wildcard takes every
addressee that begins with those letters. Now the side feed resolves the
name itself, shuffles the addresses and tries the main feed's address last;
it reads the server's name from `# logresp` and moves on when it is the
main feed's (the same server by another address, IPv4 beside IPv6), and
settles for it only when nothing else answers. The filter is `g/X/X-*` per
watched call. `check_side_feed` gained both, seen failing on v3.3.15 and on a
mutation (the name test removed).

## F-2026-11-25-01 — an automatic reply from a real callsign went to the model

**Fixed in v3.3.17.**

**Asked:** the operator, after a look at another APRS client's auto-reply:
was there not already a guard against reply loops? There were three, and
none covered this case. F-2026-09-20-05 drops senders whose name is not
callsign-shaped (QRX, WXBOT). The 120 s text dedup and the token bucket
limit repeats. A receipt sent by a station's auto-responder comes from a
real callsign, and STN126's receipts (F-2026-09-27-01) each end in a
different time of day ("Mesajiniz alindi. Tesekkur ediyoruz - DARD81
(19:05:25)"), so no two of them are the same text.

**Measured with a stub model on v3.3.16.** Each of these drew one model
call and two transmissions (the answer and one resend): that client's
default auto-reply ("Mensagem recebida. Retornarei assim que possivel."),
STN126's receipt, "Auto-reply: I am away from the radio", "73" and
"tnx 73". An auto-responder receipts the answer too, so a question sent
from a station with one switched on costs one extra model call per receipt
that gets past the bucket.

**How often, live.** No automatic reply reached DMWGPT in the 14 days of
`message_history`; 147 messages to it are in the journal since 2026-08-22.
In the 20,436 stored messages of other traffic the new test calls 82 of
them automatic replies, in 3 distinct texts. All three are receipts: STN126's
(79) and two of one form from two other stations. No question was among
them.

**What changed.** A message that reads as an automatic reply (a short
multilingual list: auto-reply, message received, I am away, will reply;
mensagem recebida, retornarei; mesajiniz alindi, otomatik yanit;
Nachricht erhalten, abwesend; and French and Italian equivalents) and does
not ask anything, and a sign-off on its own (QRT, 73, tnx, bye), is acked
and not answered. No model call, no transmission beyond the ack. "Does not
ask anything" means no question mark, no question word at the start and no
Turkish question particle. `_QUESTIONISH` is too loose for this: "will reply
when back" contains WHEN. Of the 147 journal messages, 2 are now left
unanswered: "bye" and "QRT".

**Cost.** A person who sends just "tnx" or "73" now gets an ack and no
"you're welcome". On APRS the ack is the usual answer to that. An
auto-reply in a language or wording not on the list still gets one answer.

Check: `check_auto_reply`, seen failing on v3.3.16 and on two mutations
(no sign-off test; no question test).

---

## F-2026-11-29-01 — the e-mail bridge's alias kept other people's mail to the public service

**Changed in the live config, no release.** The software defaults stay.

**Asked:** the operator, seeing messages grow in the panel, concerned that errors among them could be critical.

**Measured 2026-11-27, live `message_history`.** In 14 days the Email channel
held 490 messages, all received, none sent. Every one was addressed to
`EMAIL`, the address of the public APRS e-mail service. One station sent 266
of them: a sensor reporting every 15 minutes to a Gmail address. The rest came
from about 30 others. In that period nothing went out from `EMAIL` (0 rows
ever) and the bridge acted on no message, because it serves only the
operator's callsigns and linked users (F-2026-10-19-01 noted the shared name
and left it).

The fault is in what was kept. `_build_channel_map` labels every message to
an `allowed_recipients` alias as Email, and `_msg_kept` keeps a bridge
channel whoever is on either end (`check_bridge_visibility` rule 2). So third
parties' addresses and mail text were stored for the 14-day retention. The
public app does not serve them (`/api/messages` on 8082 returns 404), but
the store went against the rule that other people's traffic is not archived.

The panel's other counters showed nothing critical:
- 30 days of MTA events: 5,531 dropped connections, 382 rejected senders and 33 rejected relays, all from scanners on port 25 and all refused.
- 4 days of journal: 172 Telegram poll 502s.
- DMWGPT answered every question it should have.

**Changed 2026-11-29, `/etc/aprs-agent/aprsconfig.toml`** (backup
`.bak-20261129-102328`): every bridge alias now starts with `DMW`, beside
DMWGPT. Each name was checked against the 444,188-station registry and the
stored messages, and none of them occurs there.

| Service | Before | Now |
|---|---|---|
| e-mail | `EMAIL`, from `EMAIL-5` | `DMWEM`, from `DMWEM-5` |
| Telegram | `TGSEND` | `DMWTG` first, `TGSEND` kept |
| Bluesky | `BSKYSEND` | `DMWBS` first, `BSKYSEND` kept |
| WhatsApp (off) | `WASEND` | `DMWWA` first, `WASEND` kept |
| X (off) | `twsend`, `TWSEND` | `DMWTW` first, both kept |

- **Why these letters:** the names were picked for the radio keypad. D, M, W, T and G each take a single press, so DMWEM costs 6 key presses where DMWMAIL costs 11.
- **Why first in the list:** the first alias is the one the Telegram bot names in `/bagla`, and the one SERVICES lists.
- **The old names:** they are not anyone else's, so radios with TGSEND in memory keep working.
- **EMAIL:** dropped, so messages to it are world traffic again and are not kept. The rows already stored go at the 14-day limit.

The landing page guides moved to the new names. The software's defaults
(`EMAIL`, `TGSEND`, ...) are unchanged, because a default shared by every
install would collide between installs. The template now warns that `EMAIL`
is the public service's address.

---

## F-2026-11-29-02 — the beacon locator came back as the neighbouring square

**Fixed in v3.3.18.**

**Reported by:** the operator, entering the new home's locator in the web
GUI: KM38NL20DT, then Save and reload, came back as KM38nl10.

**Cause.** The form does not store the locator. Typing one fills lat/lon
through `m2ll()`, and on load `latlon2m()` makes a locator again from the
saved lat/lon. That round trip had two faults:
- `m2ll()` returned the square's south-west corner. Saved as APRS text
  (3827.50N 02706.00E), the corner sits on the line between squares, and
  `latlon2m()`'s float remainders put it in the neighbour (KM38nl10).
- Both functions stopped at eight characters, so the "DT" of a
  ten-character locator was dropped without a word.

The beacon then sent the corner of the eight-character square: in this
case 3827.50N 02706.00E against 3827.70N 02706.07E, about 380 m. A 7-character
half-typed locator produced NaN in lat/lon.

**Measured with the new check on v3.3.17.** Of 20,010 locators, none
survived the round trip.

**Fix.** `m2ll()` now accepts 4, 6, 8 or 10 characters and returns the
centre of the square given; anything else, including a half-typed locator,
returns null and leaves lat/lon alone. `latlon2m()` writes ten characters,
counted in whole steps of the finest square, so no float remainder can carry
over. The saved text's 0.01-minute rounding (at most 0.005') stays inside
half a ten-character square (0.0052' of latitude). After Save the form shows
ten characters, whatever length was typed.

The Desktop GUI (frozen at 2.8.0) has its own `latlon_to_maidenhead` and was
not looked at.

Check: `check_locator_roundtrip`, seen failing on v3.3.17 (20,010 of
20,010) and on three mutations: corner instead of centre, eight characters
out, and no guard on half-typed input.

---

## F-2026-11-29-03 — the beacon form took only APRS text, and 38.9999999° came out as 3860.00N

**Fixed in v3.3.19.**

**Asked:** the operator, comparing the beacon's `3827.70N 02706.07E` with a
map showing 38.461731, 27.101139: what type are our coordinates, why do
they differ, what would make them universal.

**Answer measured.**
- **Same datum:** both are WGS84. APRS writes degrees and decimal minutes (DDMM.mm), maps write decimal degrees. Ours in decimal degrees is 38.461667, 27.101167.
- **The 7 m:** two causes.
  - APRS carries 0.01′, which here is 18.5 m of latitude and 14.5 m of longitude.
  - The beacon sends the centre of KM38NL20DT, while the map shows the point clicked. That square is about 30 m × 19 m, and both points lie inside it.

**Fault 1, the input.** The form accepted only the APRS form. A position
copied from a map had to be converted by hand. Typed into the latitude field,
it was misread on every keystroke: `pLat("38.461731")` gives 38.0077°.

**Fault 2, found in the same look.** `aprsLat()` and `aprsLon()` rounded
only the minutes, so a value within 0.005′ below a whole degree came out with
60 minutes. `aprsLat(38.9999999)` gave `3860.00N`, which is not a valid
position.

**Fix.**
- `ddPair()` reads a pair the way maps write it: comma or space, N/S/E/W, a minus sign, a degree sign. `dd1()` reads one value for its own field.
- Lat, lon and locator turn a pasted pair into the APRS form on `change`. Both fields and the locator are filled.
- A readout under the fields shows the decimal degrees of what will be sent.
- `aprsLat()` and `aprsLon()` now round the whole value to 0.01′ before splitting it.
- APRS text (four or five digits before the point) is never read as degrees.

**Offered, not chosen:** the operator took the decimal-degree input only.
- `!DAO!`, which adds about 1.8 m of resolution.
- The compressed position format, which goes below 1 m.

For a fixed home station both mostly add exposure, not use.

Check: `check_decimal_degrees`, seen failing on v3.3.18 (7 problems) and with
the old `aprsLat` alone (3860.00N). Tried in the local panel, in both
languages: a pasted pair into lat and into locator, and a single `-70.5` into
lon.

---

## F-2026-11-29-04 — a six-character locator came back as ten

**Fixed in v3.3.20.**

**Reported by:** the operator, an hour after v3.3.18. "KM38nl" came back as
"KM38nl55aa" after Save. Someone who meant a wide square would take that
for a typing error.

**Cause.** The locator was not stored. The form rebuilt it from the saved
lat/lon, which v3.3.18 made the centre of the square typed, so the rebuilt
locator always had ten characters. For a six-character square the extra
four are the middle of it ("55aa"), a precision nobody entered.

**Fix.** Save sends the locator as typed (`fixed_beacon.locator`, display
only; the beacon still sends lat/lon). On load `bcnLocShown()` shows the
saved locator at its own length while the saved position still lies inside
it, normalised to the usual case (KM38nl20dt). A position changed some other
way (lat/lon typed, the file edited) shows its own ten characters.

Check: `check_locator_roundtrip` rule 5, seen failing on v3.3.19 (no
`bcnLocShown`) and with the shown locator always ten characters (4
problems). Tried in the local panel: KM38nl, Save, reload, KM38nl.

## F-2026-11-29-05 — a Save reached the running agent only after Stop and Start

**Fixed in v3.3.21.**

**Reported by:** the operator, with an aprs.fi screenshot: TA3HX-5 shown in
Yamanlar, 2.5 km from the station, asking why it showed an unrelated place.

**Measured.** The registry held TA3HX-5 at 38.47917, 27.125 (the centre of
KM38nl), last heard 11:51:40 UTC. The config file held 3827.70N 02706.07E,
written 12:04:41 UTC. The agent's run had started 10:36 UTC (the v3.3.20
deploy) and had read the KM38nl centre saved earlier from the form. So
the panel had said "saved" and the beacon would have kept the old position
until the next restart. I restarted it, and at 12:07:28 UTC it sent
3827.70N 02706.07E. That restart cost the run's counters and about 20 s of
feed.

**Cause.** `save_config` wrote the file and nothing else. Since v3.0.3
(2026-07-24) the only answer to that was a log line asking for Stop and
Start. That line was easy to miss, and Stop and Start drops the APRS-IS
connection and the run's counters. The operator remembered the web GUI's
Save-then-reload as the cure. That reload was the page's (v3.3.18-20, the
locator shown back); it never touched the agent.

**Found on the way** (both seen through `check_live_apply`):
- **The AI gateway's provider did not follow a running change.** The
  gateway re-reads its section from the file (for the whitelist) but kept
  provider, endpoint and model from Start. A provider changed while running
  was asked with the new key at the old endpoint.
- **The beacon accepted latitudes that are not APRS.** Its validation
  checked length and hemisphere only, so `38.4N` passed and would have gone
  on air as `!38.4N/...`.

**Fix.**
- **Save applies live** (`live_apply.py`). It runs on the agent's own loop.
  - Only extensions whose section changed are touched. SMTP also follows a
    change to IMAP, whose section it reads.
  - The AI gateway takes the new section in place, so conversations, kept
    answers and resends waiting for an ack survive.
  - The others are built again through the same factory Start uses
    (`_build_ext`). Each new instance takes over message numbers and rate
    windows, plus the Telegram update offset and the SMTP code-mail limits.
    The new set is swapped into the registry in one step, the old instances
    are closed (their tasks cancelled; the logger closes only its own file
    handler and ends its compression thread), and the new ones are started.
  - The running config's sections are updated in place, because the
    silence, propagation and station-AI loops hold references into them.
    `ai_ok` is now read on every scan.
  - Connection settings (server, port, callsign, filter, world feed, rate
    limit, repeater DB, extension server) and the monitor and station AI
    loops still need Stop and Start. The panel names them when they change.
  - A section that fails to build leaves the old instance and the old
    section running, and is named in the log.
- **The beacon follows the file** (also for `main.py`). It stats the config
  every 30 s between beacons and sends at once when an on-air field changed.
  A locator-only change sends nothing. A section that does not validate is
  logged and ignored.
- **Beacon validation** requires DDMM.mmN/S and DDDMM.mmE/W (spaces allowed
  for ambiguity), minutes under 60 and degrees in range.
- **The AI gateway** re-derives provider, endpoint and model whenever its
  section changes.

Check: `check_live_apply`, seen failing on v3.3.20 (10 problems). Seven
single mutations of the new code are each caught: the in-place section
update, the provider re-derive, the Telegram carry, the locator-only
compare, the registry swap, closing the old instance and the logger's
handler removal. The handler one survived the first version of the check
and needed a case with file logging switched off. Tried in the local panel
against a fake APRS-IS server. The latitude was changed and saved without
Stop: the new beacon went out within a second, the server saw one login
only, and the log said "Applied to the running agent, no restart:
fixed_beacon". A callsign change was answered with "Takes effect only after
Stop and Start: callsign".

---

## F-2026-11-29-06 — the beacon form took no position as YAAC writes it, and the symbol table went on air unchecked

**Fixed in v3.3.22.**

**Asked:** the operator, setting the same station position in YAAC and in
the web GUI: the two did not seem to speak the same format.

**Measured on v3.3.21.**
- Same format, written differently. YAAC shows degrees and decimal minutes in separate boxes with a decimal comma (38° 27,70' N); APRS text is the same numbers run together (3827.70N).
- The form read only APRS text and decimal degrees.
  - `38 27,70 N` was not converted at all.
  - `3827,70N` reached the server and was refused.
  - A GPS unit's `N 38° 27.700` and a DMS `38°27'42"N` were not read either.
- `symbol_table` and `symbol` were sent as typed. A lower-case overlay (`i` with `&`), two characters, or an empty symbol made a packet no map draws. The form gave no word on overlays.
- In the same look, YAAC held 3827.29N 02706.44E, the previous home's KM38nk, about 930 m from the beacon. The operator updated it.
- Correction to my own advice on the way: I suggested the agent's beacon could take YAAC's `I&` iGate symbol. It should not, because the agent's beacon is TCPIP-only and gates nothing.
- Co-located stations are offset by a few tens of metres on purpose, so the map does not stack them. That is a custom, not an error.

**Fix.**
- `geo1()` reads one coordinate as APRS text, decimal degrees, degrees and decimal minutes, or degrees, minutes, seconds.
  - A comma inside one value is a decimal comma.
  - The hemisphere may come first or last, and must suit the field.
  - Minutes or seconds of 60 and a fraction before the last part are refused.
- `geoPair()` splits a pasted pair at its hemisphere letters, latitude first.
- Below the fields the position is shown as decimal degrees, YAAC's degrees and minutes, and DMS, with a decimal comma in Turkish. The form doubles as a converter.
- A hint under Symbol explains the table and the overlay. The table is upper-cased on Save.
- The beacon refuses a table other than `/`, `\` or A-Z/0-9, and a symbol other than one printable character. Through live apply a refused section keeps the running one.

**Check:** `check_coord_forms`.
- Seen failing on v3.3.21 with 19 problems.
- Catches six mutations: no decimal comma, no hemisphere check, seconds ignored, no 60-minute guard, prefix-style pairs split wrong, lower-case table accepted.
- `check_decimal_degrees` was updated for `geo1`, which replaced `dd1`.

**Tried in the local panel:**
- `38 27,70 N` and `27°06,07'E` became 3827.70N 02706.07E, with locator KM38nl20dt.
- `N 38° 27.290 E 027° 06.440` pasted into the latitude field filled both fields.
- In Turkish the readout showed `38° 27,70' N  27° 06,07' E`.

---

## F-2026-11-29-07 — the public map's title and description named only the software

**Fixed in v3.3.23.**

**Asked:** the operator, after a Google search showed the project through an AI summary while `site:aprsagent.com` listed only the landing page.

**Measured.** The public page (map.aprsagent.com) is the admin panel's `index.html` with `window.PUBLIC` injected. Its `<title>` was "APRS-Agent" and it had no description, so a search result for it said nothing about a map.

**Fix.** Only the public variant of the page changes. The admin panel keeps "APRS-Agent".
- Its `<title>` becomes "Live APRS map – outage alerts and propagation openings · {public_title}".
- A description and og tags are injected, in the same words as its `llms.txt`.

**Check:** `check_public_site`, item 6. It fails on v3.3.22 with four problems: no title and no description, with and without a base URL. It also requires that the admin panel's title is unchanged.

The landing site's changes from the same review live in the site repo: English text in the HTML, JSON-LD, sitemap dates from git, the bridge dialogs after the footer.

---

## F-2026-11-30-01 — the beacon's status text had no field in the web panel

**Fixed in v3.3.24.**

**Reported by:** the operator, going to change the beacon's status after the comment, finding no status field in the panel.

**Measured.**
- The beacon has sent `status_text` as a separate status packet after each beacon since it was added. aprs.fi shows it as "Last status".
- The panel had no field for it. Only an edit of the config file could change it.
- A Save kept the value, because the form saves only the keys it posts (`apply_partial`). So nothing was lost, but nothing could be changed either.
- In the same look, the AI gateway's own `status_text` has no panel field either. It was not changed in this release.

**Fix.** A Status field under Comment, limited to the 62 characters the beacon sends, with an EN/TR hint. It is filled on load and posted on Save. HELP has a row for it in both languages.

**Check:** `check_beacon_form`. Every key of the fixed_beacon section in `config.DEFAULTS` must be posted by Save and filled on load. It failed on v3.3.23 with 5 problems.

**Tried in the local panel:** typed a status and saved. The config file held it, and after a reload the field showed it.

**Follow-up, v3.3.25:** the AI gateway's `status_text` and `status_interval_mins` now have fields too: AI Gateway → Status and Status interval. They are filled on load, posted on Save and taken live. Its `wx_radius_km` still has no field; that was out of scope for this request. `check_beacon_form` item 4 failed on v3.3.24 with 7 problems.

**Follow-up, v3.3.26:** `wx_radius_km` has a field now; see F-2026-11-30-02. "Out of scope" above should have been a question to the operator, not a note.

---

## F-2026-11-30-02 — 13 settings had no field in the web panel, and only one at a time was ever found

**Partly fixed in v3.3.26.**

**Reported by:** the operator, on hearing that the AI gateway's weather radius still had no field: they had not known, and had not been asked.

**Measured.** Every key in `config.DEFAULTS`, compared with what the panel's Save (`getCfg`) posts. 13 keys are never posted:
- top level: `public_title`, `public_subtitle`, `public_home_url`, `public_contact_email`, `public_base_url`, `public_privacy_url`
- logger: `log_file`, `log_max_mb`, `log_backups`, `log_compress`
- whatsapp: `app_secret`
- imap: `mta_log`
- ai_gateway: `wx_radius_km`

A Save keeps all of them (`apply_partial`), so nothing is lost; they can only be changed in the config file. `rate_notice` and `daily_notice` (ai_gateway) are config-file only as well, but they are not in DEFAULTS, so this comparison does not see them.

Each earlier gap was found by the operator reaching for a field that was not there: the beacon status (F-2026-11-30-01), then the gateway status. Nothing compared the whole list.

**Fix.** AI Gateway → Weather radius (km). It is filled on load, posted on Save and taken live, because the gateway reads it from the live config for each question. A 0 or an unreadable value is saved as 250, because the gateway reads 0 as its default. HELP has a row in both languages.

The other 12 are listed by name in the check's `NO_FIELD`. Whether each should get a field is not decided yet.

**Check:** `check_panel_fields`.
- Every DEFAULTS key must be posted by Save and filled on load, or be named in `NO_FIELD`.
- A `NO_FIELD` entry that is posted, or is not in DEFAULTS, fails too, so the list cannot go stale.
- It fails on v3.3.25 with 1 problem (`wx_radius_km`).
- 5 mutations are caught: the loader line removed, a stale entry, an unknown entry, a top-level key dropped, a monitor key dropped.

**Tried in the local panel:** typed 120 and pressed Save; the config file held `wx_radius_km = 120`, and after a reload the field showed 120. With 0, empty or −5, Save posts 250. The Turkish label and hint show after a language switch.

**Follow-up, v3.3.27:** the operator decided.
- **Fields added.**
  - The public page's six settings (title, subtitle, Home link, page address, data contact, privacy link): under Connection, after Public View Port.
  - The AI gateway's `rate_notice` and `daily_notice`. They are now in DEFAULTS as empty, which means the gateway's own wording; the panel shows that wording as the placeholder and stops at 64 characters.
  - All eight are taken live. In the local panel, a Save changed the public page's title, header, canonical address, llms.txt and sitemap with no restart, and the gateway sent the custom notices.
- **Kept in the config file**, named in `NO_FIELD`: the four logger file settings, `mta_log` and `app_secret`. They are server paths and a webhook secret, written once at setup.
- **HELP had a "Title / Subtitle" row for a field that did not exist.** It is now six rows, one per field.
- **`check_panel_fields`** item 4 checks that the notice placeholders equal the gateway's own text. The check fails on v3.3.26 with 8 problems.

## F-2026-12-03-01 — on a phone the Messages tab showed every column but the message

**Source:** the operator, from an iPhone (admin panel, kept view, filter "Dmw").

The table has six columns: time, direction, from, to, channel, message. At
375 px the first five fill the screen and Message sits to the right, reached
only by a sideways scroll nobody would guess at. Its text wraps
(`white-space:normal`) inside that unseen cell, so the visible rows grew to
three lines of empty height. What was on screen was who wrote to whom, never
what was written.

**Fix, v3.3.28:** below 700 px the Messages table is laid out as blocks. Each
message is two lines: time, ▲/▼, `FROM → TO` and the channel badge, then the
text on a full-width line that wraps (long unbroken words too). The header
row is hidden; the cells keep their colours and the callsigns stay tappable.
Above 700 px nothing changes.

Measured in Chromium at 375 × 812 with five messages (one bulletin, one
80-character unbroken word): no horizontal overflow (`scrollWidth` 375), the
text runs from 12 to 363 px, a one-line message takes 53 px and a two-line
one 71 px. Light and dark themes both checked. At 1024 px the table is the
table it was (`table-row`, header shown). Not yet seen on the operator's
iPhone.

**`check_msg_phone`** fails on v3.3.27 with 9 problems: no cell roles, header
shown, row still a table row, text not on its own line.

**Seen, 2026-12-03:** the operator checked v3.3.28 on the iPhone; it reads
well. The "not yet seen" above is answered.

## F-2026-12-03-02 — map requests waited 7-18 s for the station list about once a minute

**Source:** the audit of 2026-12-03, measured on the server.

A probe of `/api/stations` every 2 s for 10 minutes, on the server against
the public port: 10 of 227 answers took 7.3-17.8 s, one every 40-80 s; the
rest took about 0.03 s. `/api/info`, probed at the same time, stayed under
0.6 s, so the event loop was not blocked: the waiting request was.

Every map request (`/api/stations`, its `bbox` form, `/api/clusters`) went
through `StationDB._slim_all()`, and when the adaptive cache window (four
times the last build) had run out, the request waited for the rebuild. The
rebuild sorts the whole registry (459,288 stations on the day; 419,192 on
2026-11-18) and built a 45-key `to_dict()` per station to keep 16 keys. On a
copy of the 2026-12-02 database (456,109 stations), on the desktop, the
rebuild took 5.2 s, 70% of it in `to_dict()`; on the server it competes for
the GIL with packet ingest.

**Fix, v3.3.29:**

- the rows are read straight off each record: 2.4 s instead of 5.2 s on the
  same copy, and the JSON of all 456,109 rows is byte-identical to the old
  path
- once rows exist, a stale cache starts one rebuild in the background and
  the request is answered from the rows already there (`_slim_ready`); only
  the first request after a start waits
- `get_slim()` and `slim_clusters()` read the rows as they stand
  (`_slim_rows`), so a window running out between the handler's refresh and
  the read can no longer rebuild on the event loop; the `bbox` filter, which
  reads every row, now runs off the event loop too

**`check_slim_rebuild`** fails on v3.3.28 with 7 problems: no `_slim_ready`,
both handlers await `_slim_all()` themselves, and `get_slim()` and
`slim_clusters()` can rebuild on the caller's thread.

The registry still only grows (AUDIT-2026-11-18 §3.2): the rebuild's cost
grows with it, now behind the request instead of in front of it.

**Measured after deploy, 2026-12-03 07:39-07:47:** `/api/stations` 157
answers, none over 1 s (longest before: 17.8 s). The `bbox` form and
`/api/clusters`, probed beside it and not measured before, took 1.0-2.4 s on
33 of 314 answers: they read all rows while a rebuild runs next to them.
That is what remains; a spatial index or a smaller registry would remove it.

**Measured after deploy, 2026-12-03 07:39-07:47:** `/api/stations` 157
answers, none over 1 s (longest before: 17.8 s). The `bbox` form and
`/api/clusters`, probed beside it and not measured before, took 1.0-2.4 s on
33 of 314 answers: they read all rows while a rebuild runs next to them.
That is what remains; a spatial index or a smaller registry would remove it.

## F-2026-12-03-03 — the registry only grew; stations unheard for 30 days now leave it

**Source:** AUDIT-2026-11-18 §3.2 and AUDIT-2026-12-03 §3.1; the operator
chose 30 days on 2026-12-03.

On the 2026-12-02 database (456,109 stations, the oldest first heard
2026-07-16): 230,572 (51%) last heard more than 30 days before the newest
packet, 166,419 more than 60, 97,848 more than 90. None had a packet count
of zero. Silence judgement looks back 24 h, so it never used them. They were
walked on every start, every map rebuild and every hourly full flush.

**Fix, v3.3.30:** `StationDB.prune_unheard()` drops, from memory and from the
database, every station whose last packet is more than 30 days older than
the newest packet heard. The age is counted from the newest packet, not the
clock, so a server down for a month does not wake to an empty registry.
Records with no packet (repeater database only) stay. The persist loop runs
it two minutes after start and then hourly.

Measured on a copy of that database, on the desktop: the prune took 4.4 s
and left 225,537 stations. The map's rebuild went from 2.37 s to 0.81 s, and
the next start's load from 13.5 s to 6.7 s.

What changes for a person: the AI gateway and the station page know nothing
of a station last heard more than 30 days ago; it comes back with its next
packet, without its old AI note. The database file does not shrink: SQLite
reuses the freed pages as the registry grows again.

`ingest()` and `search()` read the registry with `in` and then `[]`. A
station pruned from the executor thread between the two would have raised
`KeyError` in the ingest path. Both now do a single `.get()`.

**`check_registry_prune`** fails on v3.3.29 with 4 problems: no
`prune_unheard`, the persist loop never prunes, and `ingest`/`search` read
with `[]` after an `in` test.

**On the server, v3.3.30 deployed 08:46:** the first prune, two minutes
after start, removed 232,536 stations (232,536 rows); the database holds
226,890. RSS 0.92 GB at 12 minutes (0.96 GB at 3 minutes after the v3.3.29
start). Probe 08:53-08:58, three map requests every 2 s: 11 of 312 answers
over 1 s, the longest 1.4 s, all but one the Turkey `bbox` form (v3.3.29: 33
of 471, longest 2.4 s). What remains is the `bbox` filter reading every row
while a rebuild runs beside it; a spatial index would remove it.

## F-2026-12-03-04 — the prune halved the station count on the stats bar and aprsagent.com

**Source:** the operator, the same day as F-2026-12-03-03: could the stats
keep showing every station tracked over the agent's lifetime?

The stats bar's Registry cell, the phone's "Heard / Registry" and
`/api/counters` `stations` (the number on aprsagent.com) all showed
`StationDB.count()`, the registry's size. Until v3.3.30 that was every
station ever tracked. After the first prune it was 226,890 instead of
459,423.

The data note also still said station records are kept "with no time
limit", on the map's About box (EN and TR) and in `llms.txt`. That had been
untrue since v3.3.30.

**Fix, v3.3.31:**

- the prune keeps the callsign alone in a `stations_gone` table
- `StationDB.count_ever()` is the registry plus the pruned callsigns that
  have not come back. A returning station is counted twice only until the
  next hourly prune recounts.
- the Registry cell (and the phone's combined cell) and `/api/counters`
  `stations` show that count. `/api/counters` `registry` and the stats
  push's `registry` remain the registry.
- the data note and `llms.txt` say: kept until 30 days after last heard,
  then only the callsign, for the count. `check_privacy_note` now requires
  the 30 days (`REGISTRY_MAX_AGE_S`) and refuses "no time limit"; it fails
  on v3.3.30 in both languages.

**Backfill on the server, before the deploy:** the 232,536 stations pruned
at 08:48 were gone from the database. Their callsigns were taken from the
04:17 backup: every callsign in it that is not in the live table, 232,529
(7 had come back since). The script ran as `aprs` against a temporary copy
of the backup, and the copy was deleted afterwards. Count after: 226,922 +
232,529 = 459,451.

**`check_registry_prune`** (items 5-6) fails on v3.3.30 with 4 problems: no
`count_ever`, and the counters, the stats push and the Registry cell do not
use it.

**Same day, outside this repository:** aprsagent.com's data section (EN, TR
and the baked English) and privacy.html (both languages, "last updated" 3
December 2026) said the same "no time limit". They now state the 30 days
and the callsign kept for the count. The landing site's counter reads
`/api/counters` `stations` and shows 459,484 again.

## F-2026-12-03-05 — every map box read every station row

**Source:** what was left of the slowness after F-2026-12-03-03. The probe
then showed 11 of 312 map answers over 1 s, the longest 1.4 s. All but one
were the Turkey `bbox` form.

`get_slim(bbox=)` (`/api/stations?bbox=`) and `slim_clusters()`
(`/api/clusters`) filtered the slim rows with a walk of all of them, about
227k after the prune. A Turkey view read every station in the world to find
the few thousand inside it. That took ~100 ms on an idle server and much
longer while a rebuild held the GIL beside it.

**Fix, v3.3.32:**

- `_slim_all()` builds, with the rows, a 1-degree grid:
  `{cell: positions of its rows}`. Each cell is newest first, like the rows.
  - The keys are ints (`_cell_key`), not `(lat, lon)` tuples.
  - The cells are `array("i")`, not lists.
  - Rows and grid are published in one assignment (`_slim_state`), so a
    reader on another thread never pairs new rows with an old grid.
- `_bbox_rows()` reads only the cells the box touches.
  - A cell wholly inside the box is taken without testing its rows.
  - Positions are sorted back into row order, so the answer is the same rows
    in the same order the walk gave.
  - A box with more cells than the grid holds (the world) keeps the old walk
    unchanged, because gathering nearly every row costs more there.
  - NaN bounds match nothing, as before.
  - Infinite bounds are clamped.

**Measured on the server**, `nice` 19, Python 3.12, against a copy of the
live database (226,959 stations), old and new code in the same process,
medians of 9:

| request | v3.3.31 | v3.3.32 |
|---|---|---|
| Turkey `bbox` | 104.7 ms | 3.1 ms |
| Istanbul `bbox` | 86.6 ms | 1.5 ms |
| Europe `bbox` | 121.8 ms | 32.5 ms |
| world `bbox` | 148.6 ms | 143.8 ms |
| Turkey clusters, 24 h | 41.3 ms | 3.1 ms |
| Europe clusters, 24 h | 66.4 ms | 71.3 ms |
| world clusters, 24 h | 91.9 ms | 105.3 ms |

Every answer was identical.

**The cost:** the rebuild is slower, 1.50 s → 1.80 s (median of 7, +20%).
Building the grid alone takes 206-232 ms.
- Five ways of writing that loop all measured 210-290 ms. It is CPython's
  per-row work, not the data structure.
- The rebuild runs at most once per four of its own durations, so the grid
  costs about 4% of one core while the map is in use. A Turkey view saves
  ~100 ms per request.
- The world-scale clusters are 5-15% slower: the walk is the same, but the
  rows pass through a list first.

**`check_slim_index`** compares `get_slim` and `slim_clusters` with the old
walk on random registries and 300+ random boxes (edges, poles, antimeridian,
west > east, NaN and infinite bounds). It also fails if a Turkey box iterates
the rows at all. It fails on v3.3.31 ("a Turkey-sized box walks every row").

`check_slim_rebuild` item 3 now follows the bbox reads through
`_slim_snapshot()` to `_slim_rows()`. It fails if `_slim_snapshot` calls
`_slim_all()`.

**On the server, v3.3.32 deployed 09:59 CET.** Warm probe 10:06-10:10,
three map requests every 2 s, 297 answers.

| request | p50 | p95 | max |
|---|---|---|---|
| Turkey `bbox` | 38 ms | 206 ms | 0.43 s |
| Turkey clusters | 15 ms | 404 ms | 0.60 s |
| Europe clusters | 143 ms | 623 ms | 1.31 s |

- 2 answers were over 1 s, both Europe clusters. v3.3.30 had 11 of 312,
  mostly the Turkey `bbox`.
- An earlier probe from 10:01 had one 4.85 s answer, a Turkey `bbox`. Its
  time was not logged. That probe began as the first prune was due, two
  minutes after start. That is likely the cause, but it is not shown.
- What remains is the Europe clusters view. With a 24 h cut, the cells
  visit about as many rows as the old walk did. Its tail comes from the
  rebuild competing with it for the GIL, not from the filter.

**v3.3.33, same day: no map request slower than v3.3.31.** The operator
judged v3.3.32's trade too heavy, because speeding up Turkey slowed the
others.

Fix:
- `_bbox_rows()` now returns `None` where the walk is cheaper, and the
  caller then runs v3.3.31's walk line for line. That covers a box with
  more cells than the grid, and a box with a time cut whose cells hold
  over 20% of all stations (`_GRID_CUT_SHARE`).
- With a cut the walk reads only the recent rows, so the cells win only
  for a small share. Measured breakeven: cells faster for the USA (21%),
  slower for Europe (29%).
- The walk path's only addition is that decision: 0.41 ms for the Europe
  box, nothing for the world.

Server, live copy, 21 alternated runs each, every answer identical to
v3.3.31:

| box | `bbox` | clusters 24 h | clusters 1 h |
|---|---|---|---|
| Turkey (2%) | 103 → 2.6 ms | 41 → 3.6 ms | 30 → 2.1 ms |
| Germany (10%) | 97 → 11 ms | 47 → 25 ms | 33 → 19 ms |
| Europe (29%) | 113 → 28 ms | walk, 67 vs 68-70 ms | walk |
| USA (21%) | 110 → 23 ms | walk | walk |
| Japan (1%) | 105 → 2.2 ms | 43 → 5.0 ms | 29 → 3.1 ms |
| world (85%) | walk | walk, 96 vs 96 ms | walk |

**The rebuild's +20% stays; the operator accepted it.** It runs in the
background, so no request waits for it. The map data refreshes about 1 s
later (the window is four rebuilds long).

Four attempts to absorb it, all measured on the server against v3.3.31's
~1.2-1.3 s, all with identical rows. None should be tried again:

| attempt | rebuild time | note |
|---|---|---|
| dict comprehension over `attrgetter` | ~1.65 s | |
| memo of each station's values, row reused when unchanged | ~1.35-1.43 s | 60 MB more memory; rebuilding the memo dict each time took 3.2 s, from GC |
| a pointer to the previous row only, compared through `map(row.get, ...)` | ~1.6 s | |
| empty values filtered at C level (`compress`, `map(is_not)`, `map(ne)`) | ~2.0 s | the iterator objects per row cost more |

On this server CPython spends 1-4 µs per station on any per-row work, so
checking whether a row changed costs about as much as building it.
Removing the full rebuild would mean updating the rows as packets arrive
instead of every few seconds: a redesign, not measured.

**`check_slim_index`** item 2 now probes clusters with a four-cell box; a
Turkey box holds 40% of its synthetic registry, where the walk is the
right choice. It fails on v3.3.31 for the `bbox` and for the clusters.

**On the server, v3.3.33 deployed 11:42 CET.** Probe 11:45-11:49, the
same three requests every 2 s, 300 answers. Turkey `bbox` p50 34 ms, p95
125 ms; Turkey clusters p50 13 ms; Europe clusters p50 143 ms, max 0.77 s.

One answer was over 1 s: a Turkey `bbox` at 11:45:26, 3.07 s. The first
prune had run at 11:44:30, so it was not the prune. The 4.85 s answer after
the v3.3.32 deploy also came 2-3 minutes after a start. Neither appeared
in a warm window. The cause is not found; the minute's `save_sqlite` is a
candidate, not shown.

**Correction (F-2026-12-03-08):** found. The first map request after a start
waits for the first full build of the rows, and these were the probe's first
requests: after the v3.3.35 deploy the first one took 5.56 s, with no other
map request before it in the access log.

## F-2026-12-03-06 — the map rows were all rebuilt every few seconds for a few hundred changes

**Source:** F-2026-12-03-05 left the rebuild at +20% and named the cause:
every refresh built all ~227k rows while only the stations heard since the
last one had changed. The operator asked for the redesign.

**Measured:** 65 stations heard a second over the last minute (44/s over
ten), 86 packets a second. A 6-second window changes ~400 of ~227k rows.

**Fix, v3.3.34:** the rows are kept record by record.
- `StationDB.slim_mark(rec)` queues a station.
  - Called by `ingest` after all its changes, `load_repeater_db`,
    `prune_unheard` (the row leaves) and the AI note in `_analyze_one`.
  - A flag on the record (`slim_dirty`) holds each station in the queue
    once, so the queue never exceeds the registry.
  - `load_sqlite` asks for a full build.
- A refresh rebuilds only the queued rows and those whose online time ran
  out, from a heap of the times they go offline.
  - A row with a new `last_seen` moves to the newest end of the order and
    of its cell.
  - A row that changes cell without being heard (the repeater database
    gave it a position) is placed in its cell by `last_seen`.
  - It then publishes a new list and a copy of the grid with the touched
    cells replaced. Readers only see published, unchanging objects; the
    refresh thread alone changes the structures.
- No lock between ingest and refresh. `_slim_lock` only keeps two
  refreshes apart.
- **Full build:** at start and after a load. Also on any error in the
  incremental path (counted in `slim_errors`), and when a row would go out
  of order because the clock went back (counted in `slim_resorts`).
- **Safety net:** every 15 minutes (`_SLIM_AUDIT_S`) a full build is
  compared with the kept rows: every row, the order and the cells. Stations
  changed while it runs are not counted. Any difference triggers a full
  rebuild. Every audit writes one journal line: `[stations] audit: N
  differences in M rows`.
- The grid's cells now hold the rows themselves, newest first.
  `_bbox_rows` sorts what it gathers by `last_seen`. Stations heard in the
  same second may come in another order than the walk's; nothing else
  differs.
- The ETag token changes only when a row changed, and with every start.

**Measured on the server**, two copies of the live database (227,146
stations), the last 160,000 real packets from `packets.log` (30 minutes)
fed to v3.3.33 and v3.3.34 alike, the clock moved with the packets:

| | v3.3.33 | v3.3.34 |
|---|---|---|
| refresh (every 2 s for v3.3.34) | full rebuild, median 1,805 ms, max 3.6 s | median 22.8 ms, p95 58.8 ms |
| rows differing from a full v3.3.33 rebuild, checked each minute | | 0 every time |
| differences found by the six audits | | 0 each |
| errors / re-sorts | | 0 / 0 |
| ingest per packet, 100,000 real packets | 78.2 µs | 80.1 µs |
| memory of the first build (RSS) | +79 MB | +107 MB |

The maximum refresh, 2.6 s, is the 15-minute audit.

**Costs:**
- About 28 MB of memory.
- 1.9 µs per packet, about 0.02% of one core at 86 packets/s.
- A state-holding structure where every refresh used to start over; the
  audit is there for a change nobody queued.
- The map's rows now turn over every 2 s instead of ~7 s, so a poll every
  5 s will hardly ever get a 304. Measured on the live access log
  (anonymised), 14 days to 3 December: 2,879 map API answers, 39 of them
  304 (1.4%), none for `/api/clusters`. Losing them costs at most ~1.5 MB
  in two weeks against 52.5 MB sent.

**`check_slim_live`** checks:
- 20 changes rebuild 20 rows, not every row.
- 60 random rounds of packets, moves across cells, type changes, AI notes,
  prunes and time passing equal a full build written out in the check, in
  rows, order and grid.
- A station given a position by the repeater database lands in its cell
  by when it was heard.
- An unqueued change is found by an explicit and by the timed audit.
- The queue and the offline heap are bounded.
- A failing refresh and a clock going back fall back without raising.
- Packets, prunes, refreshes and reads on six threads at once raise
  nothing.
- An AST scan: every assignment to a map-row field is in a function that
  queues (or runs only from one).

It fails on v3.3.33 with 7 problems. Nine deliberate faults were each
caught: offline times ignored, a moved row left in place in its cell, the
queue without its flag, the AI note not queued, a pruned row kept, a cell
not re-sorted, a blind audit, the clock check off, and ingest not queued.
Two were missed at first: the timed audit repaired them before the
comparison, and no test gave a station a position without a packet. The
check now runs the audit only where it means to, and item 2a uses the
repeater database.

`check_slim_index` item 1 compares the order by `last_seen`, for the
same-second ties.

**Correction (F-2026-12-03-07):** the bullet on the grid's cells above cost
every `bbox` request time, which this entry did not measure: Europe 27 → 84
ms against v3.3.33. Since v3.3.35 the cells hold the rows' numbers again and
the order is the walk's exactly, same-second ties included.

## F-2026-12-03-07 — v3.3.34 made every large `bbox` slower than v3.3.33

**Source:** after the v3.3.34 deploy, the operator's standard (no request
slower than before) was checked with a query A/B, which F-2026-12-03-06
had not run. On the server, a copy of the live database, v3.3.33 and v3.3.34
on the same registry in one process, requests interleaved, medians of 21:

| `bbox`, limit 3000 | v3.3.33 | v3.3.34 |
|---|---|---|
| Turkey | 2.7 ms | 4.5 ms |
| Germany | 12 ms | 23 ms |
| Europe | 27 ms | 84-95 ms |
| USA | 22 ms | 63 ms |
| Japan | 2.2 ms | 3.3 ms |

The clusters (the time-cut path) did not change. Live, the warm probe after
the v3.3.34 deploy (381 answers, every 2 s) had one answer over 0.5 s where
v3.3.33's had ten, but the Turkey `bbox` p50 rose from 34 to 62 ms.

**Cause:** v3.3.34's cells held the rows, so `_bbox_rows` sorted what it
gathered with `key=last_seen`. Profiled on the server for Europe's 66,219
rows: gathering 5.1 ms, the sort 78.4 ms. `last_seen` (~1.76e9) is past
2**30, the size CPython's sort compares in its fast path; 66,000 such ints
sort in 28.9 ms against 14.5 ms below 2**30 (Python 3.12 on the server),
before the key function's call per row. v3.3.33 sorted row positions, small
ints, but they had to be rebuilt with the whole grid.

**Fix, v3.3.35:** each kept row has a number that rises with its place in
the order (`_slim_seq`), and `_slim_byseq` maps numbers to rows.
- The cells hold numbers, newest first, as fresh ints made together
  (`_cell_tuple`). `_bbox_rows` sorts the numbers and maps them to rows:
  the walk's order exactly, same-second ties included.
- A moved row gets the next number, and its old slot is emptied. A row
  changed in place keeps its number.
- Each refresh copies the list before changing it, so a reader keeps
  the list it was handed.
- When the holes outnumber the rows (+4096), `_slim_renumber` closes them up
  without reading the rows: about every 50 minutes on the server.
- The audit also checks the numbers: rising with the order, each pointing
  at its row, and no row kept for a station that left.

**Measured on the server**, interleaved as above, two runs:

| | v3.3.33 | v3.3.35 |
|---|---|---|
| Turkey `bbox` | 2.1-2.7 ms | 1.6-2.2 ms |
| Germany `bbox` | 10-12 ms | 9.4-11 ms |
| Europe `bbox` | 27-28 ms | 23 ms |
| USA `bbox` | 22 ms | 17-19 ms |
| Japan `bbox` | 1.3-2.2 ms | 1.5-2.1 ms |
| world `bbox` (walk) | 114-120 ms | 114-116 ms |
| Turkey `bbox` + JSON | 17-20 ms | 17-18 ms |

The clusters are within ±5% either way; the boxes flagged slower in one
run were faster in the other. Answers were identical in every case.

Fresh ints in the cells beat ints shared with the dicts by 10-15% on the
large boxes (Europe 24.8 against 29.3 ms), and an `array` by about as much;
the ints that lie together in memory sort faster.

**Costs:**
- The background refresh, replaying 40,000 real packets: median 15-20 ms
  in v3.3.34, 31 ms now (p95 ~55-74 ms → ~80 ms). Of that, ~4 ms is the
  list copy; most of the rest is republishing ~22,000 numbers a refresh,
  from the dense cells touched every time. No request waits for it; v3.3.33
  rebuilt for 1.8 s.
- Renumbering: ~0.6-0.9 s in the background thread, about every 50
  minutes, less than the 15-minute audit.
- Memory: ~6 MB for the fresh ints, ~2-4 MB for the list.

**Checks:**
- `check_slim_index` item 1 requires the walk's order exactly again, also
  for rows set without an index (`_slim_snapshot`). It fails on v3.3.34:
  same-second stations came in another order.
- `check_slim_live` reads the grid through the numbers. It requires each
  cell in the rows' order and no row kept for a station that left.
  - Items 2 and 6 renumber often (item 8).
  - Item 6's readers check that every row a box returns lies in the box.
- 22 deliberate faults were each caught, the nine of v3.3.34 and 13 new: an in-place
  change not written to its slot, no copy for readers, a moved or pruned
  row left in the list, the list not stored, renumbering with the old grid,
  from 1 or with the old cells, numbering from 1, the box answer reversed
  or unsorted, the snapshot off by one, a cell oldest first.
  - The two that were missed at first — a pruned row left in the list, the
    snapshot's numbers — were hidden by renumbering every round and by no
    test using the snapshot. Item 2 now renumbers every other round, and
    item 1 also reads through the snapshot.

**Live, v3.3.35:** two probes, three requests every 2 s.
- 15:43-15:50, three to ten minutes after the start: 23 of 450 answers over
  0.5 s.
- 16:01-16:08: 35 of 450 answers over 0.5 s. Turkey `bbox` p50 66 ms; Europe
  clusters p50 230 ms, p95 1.06 s, max 3.0 s.
- Not comparable with v3.3.34's warm probe (1 of 381): since 15:17 an
  OpenWebRX stream through an SSH tunnel had been taking about 80% of one
  core. The load average was 3.8-4.7 on four cores, 14% of the CPU in the
  kernel. The interleaved A/B above, in one process, stays the measure.
- 16:01:17 brought the first live audit and a full rebuild (F-2026-12-03-09).

**Correction (F-2026-12-04-01):** the OpenWebRX stream was not shown to be
the cause. The CPU was 70% idle at the time.

## F-2026-12-03-08 — the first map request after a start waited for the whole first build

**Source:** F-2026-12-03-05 recorded one answer over 3 s two to three
minutes after each of two deploys (3.07 s, 4.85 s), cause not found.

**Measured:** v3.3.35 started at 15:40:31. The first map request, a Turkey
`bbox` on the server at 15:42:20, took 5.56 s; the next four took 0.04-0.18 s.
The access log has no map request between the two times, only
`/api/counters`. `_slim_ready` waits when no rows exist yet, by design: such
a request has nothing to answer from. Nothing built them before the first
request.

**Fix, v3.3.36:** `on_startup` starts `_slim_ready` in the background, as it
already did for the silence cells (`cells_warm_task`). A map request that
comes while it runs waits only for the rest of the build.

**Cost:** the first build runs at every start, map or no map: 2-3 s of one
core in the background (measured 2.6-3.2 s on 3 December under load).

**`check_slim_rebuild`** item 4: `on_startup` starts the task. It fails on
v3.3.35.

## F-2026-12-03-09 — a station heard during a full build kept a misplaced row

**Source:** the first live audit after the v3.3.35 deploy, 16:01:17:
`[stations] audit: 1 differences in 227229 rows, rebuilt in full:
STN209-5 (order)`. The row's content was right; its place was not.

**Cause:** `_slim_full` sorted the records by `last_seen` and then built
their rows. The build takes 2-3 s on the server while ~86 packets a second
arrive on another thread. A station heard in between got a row with the new
time in the old time's place. The packet queued it, but the next refresh
found its row unchanged, so the row stayed until the audit. The audit stops
at the first row out of order, so the count is a lower bound.
- Before v3.3.34 every rebuild started over, so the misplacement lasted
  seconds; since then it lasted up to 15 minutes.
- What it costs a reader: the clusters' time cut stops at the first row
  older than the cut. A station misplaced among older rows went uncounted
  in the "heard in the last hour" badges, and a capped list could miss it.

**Fix, v3.3.36:**
- `_slim_full` builds every row first, then orders the rows by the
  `last_seen` each row carries. The sort is on floats, by index, with no
  tuple per row.
- `_slim_update` sorts moved rows by their own `last_seen` too; it read the
  record again after building the row.

**Cost:** the full build, A/B on the server, 12 runs each: median 2.91 →
3.05 s, minimum 2.60 → 2.67 s. A row-keyed sort through tuples cost
3.2 → 4.0 s and was dropped.

**`check_slim_live`** item 9: a packet lands, as on the other thread, after
the full build has started; after the next refresh the rows must be newest
first. It fails on v3.3.35.

## F-2026-12-03-10 — the audit counted object names with a space as differences

**Source:** the first audit of v3.3.36, 16:37:53: `[stations] audit: 4
differences in 227280 rows, rebuilt in full: STN193 A, STN211 B, STN197 B`.
At 16:38:45 a refresh also fell back to a full build: `a row went out of
order (clock went back)`. The clock had not gone back.

**Cause (the audit):** the audit wrote its findings as `callsign (what)`
strings. It then took the callsign back with `split(" ")[0]` to skip
stations changed while it ran. Object and item names hold spaces
(`STN193 A`), so it looked up `STN193`, found nothing, and counted the
station. Three of the four named were such objects; the fourth is not shown
in the line.

**Fix, v3.3.37:** the audit keeps `(callsign, what)` pairs and joins them
only for the journal.

**Correction (F-2026-12-04-01):** explained there, and not rare.

**The fallback at 16:38:45 is not explained.** Packets are parsed inside
`ingest`, on one thread, with `int(time.time())`, so their times rise in
ingest order. Since v3.3.37 the journal line names both rows: the one that
came in older and the newest kept one (`slim_last_resort`). Each such
fallback costs one full build, 2-3 s of one core in the background.

**`check_slim_live`** item 10: a station named `HB9TST A`, changed while the
audit runs, must count no difference. It fails on v3.3.36.


**Live, v3.3.37:** deployed 16:50. The first audit, 17:03:45: `0 differences
in 227318 rows`. No fallback to a full build up to 17:08.

## F-2026-12-04-01 — the map went stale with no visitors, and a busy map fell back to full builds

**Source:** a live probe on 4 December, 23:50, v3.3.37 up 31 hours. It was
meant to test whether a WebSDR listener slowed the map.

**1. Stale rows.** The first Turkey `bbox` answered with a newest station
heard 96,791 s (27 hours) earlier, and so did the one 5 s later. Since v3.3.29
requests are answered from the rows there are, and only a request started a
refresh. After a quiet day the first visitor got yesterday's map.

**2. Full builds again.** The journal named the rows this time: `STN192
1796424658 after STN203-10 1796424665 (10 so far)`, nine of them within the
first minutes of the probe. A refresh placed stations heard since the last one
at the newest end, and built everything anew if a kept row was newer. During a
full build of seconds, packets keep arriving: rows built late carry newer times
than stations already queued. So the next refresh fell back too, and the next.
Reproduced with 60 packets/s during a 3 s build: 10 of 10 refreshes fell back.
The replay in F-2026-12-03-06 could not show it: it fed packets and refreshed on
one thread.

**Fix, v3.3.38:**
- A refresh takes the kept rows newer than the oldest moved one, a few seconds'
  worth, and places them again in order with the moved ones. Over 20,000 of
  them (`_SLIM_TAIL_MAX`) it still builds in full.
- A clock that goes back is now detected as such and builds in full: stations
  turned offline may be online again.
- `_slim_keep_fresh` refreshes the rows every 15 s, visitors or not. It
  replaces the one build at startup (F-2026-12-03-08) and runs under
  `keep_running`.

**Cost:** a refresh (~31 ms, F-2026-12-03-07) every 15 s and the audit every
15 minutes, also when nobody looks at the map.

**Checks:** `check_slim_live` item 11 (10 of 10 full builds on v3.3.37, none
now) and `check_slim_rebuild` item 5 (a station heard with no request made is on
the map). Both fail on v3.3.37.

**Live, v3.3.38** (deployed 5 December 00:09): after four minutes without a map
request, the first answer took 42 ms, newest station heard 14 s before. Then
three requests every 2 s for five minutes: 4 of 375 answers over 0.5 s, all
Europe clusters (v3.3.37 before it: 12 of 303, part of it with a WebSDR
listener). First audit, 00:23:06: 0 differences; no fallback to a full build.

## F-2026-12-05-01 — OpenStreetMap's "Access blocked" picture in every map tile

**Source:** the operator, 5 December, map.aprsagent.com in Chrome: every tile
was OSM's "Access blocked — App is not following the tile usage policy" image,
also after a reload.

**Measured:** `tile.openstreetmap.org` answers a request with a browser
User-Agent and no Referer with HTTP 200, 6,725 bytes, `cache-control:
no-cache`, `x-blocked: No referer sent. Access denied.` — that picture. With
`Referer: https://map.aprsagent.com/` (or `http://127.0.0.1:8082/`) the real
tile. The site sends `Referrer-Policy: strict-origin-when-cross-origin`, which
does send the origin. A page whose policy is `no-referrer` gets the blocked
answer to a plain `fetch`; the same request with
`referrerPolicy: 'strict-origin-when-cross-origin'` gets the tile.

**Not reproduced:** in the two Chrome instances on the operator's PC and in a
separate browser, the map loaded normal tiles; Leaflet `<img>` tiles came back
normal even with `referrerPolicy='no-referrer'` on the element. So the cause in
the operator's view is not shown. The OSM wiki (edited 12 November 2026) lists
anti-tracker or antivirus software stripping Referer, a changed Firefox
`network.http.sendRefererHeader`, and scraping or rate blocks.

**Change, v3.3.39:** the tile layer sets `referrerPolicy:
'strict-origin-when-cross-origin'`, which overrides a no-referrer default of
the browser or page, and asks `https://tile.openstreetmap.org/` only: the
policy says "Use exactly" that URL, and other hostnames "may be slower or
withdrawn without notice". The a/b/c subdomains are gone.

**Cost:** none measured; one host instead of three (HTTP/2 multiplexes it).

**Check:** `check_map_tiles` (one tile layer, that host, a policy that sends
the origin); fails on v3.3.38.

**Live, v3.3.39** (deployed 5 December 08:41): the operator reloaded the map in
the same Chrome and the tiles came back. The change fixed the operator's view; which
setting stripped the Referer there was not identified.

## F-2026-12-05-02 — earthquake Objects from several stations covered the map, on top of its own USGS layer

**Source:** operator, 2026-12-05, from a screenshot of Turkey: a station's
quake objects were too many and not needed on this map.

**Measured** (live registry, 5 December):

- 285 quake objects heard in 24 h, 68 of them over Turkey, out of 13,973
  objects. 4,745 of the 65,792 stored objects are quake reports.
- At least four sources turn the same catalogues into objects: Turkish
  `EQxxxxxxx` objects with the `\!` (emergency) symbol and Kandilli-style text
  (`M2.9 KUCUKLU-DOGANSEHIR (MALATYA) D:6.2`), `hhmmss-01` objects with `\Q`
  (`EQM=3.4 BOLU ...`), the worldwide `hhmmssqMM` feed via `TCPIP/QUAKE-6`
  (`Q 4.4 69.317km Dec03 ...`) and USGS-text objects (`Earthquake 5.4 | 21 km
  ESE of Tosya`). Each quake gets a new object name and none is killed, so
  each stays on the map for its 24 h. Many are below M2.5.
- The map's own quake information is USGS: the `4.5_day` context of silence
  alerts and the M5.5+ quake-watch rings.
- One source sends `\!`, which is EMERGENCY in the symbol table; `\Q` is the
  quake symbol.

**Change, v3.3.40:** `is_quake_object()` marks an Object (never a station)
whose text, after the object header, has a quake word (whole words: earthquake,
quake, deprem, seism-, sism-, terremoto, erdbeben), a magnitude (`M2.9`,
`M=3.4`, `ML 2.0`, `MAG:3.5`, `Magnitud 3`) or, with the `\Q` symbol, the
QUAKE feed's `4.4 69.3km` shape. Map rows carry `quake_obj`. The map hides
those rows unless the legend's "Show earthquake objects" is ticked (remembered
in the browser), and `/api/clusters?quake_obj=0` leaves them out of the badge
counts. The station list, search, silence detection (objects were already
excluded) and the per-station page are unchanged.

**The first version was wrong:** "quake" without a word boundary took 48
traffic and fire objects of Quakertown, PA. With whole words, none of the
4,745 matches lacks a magnitude, "earthquake" or the QUAKE shape except 31
Greek `Seismos 1.1R` objects, which are quakes.

**Not hidden:** stations that beacon quake text (`STN186-3` "EQ M2.0 ...", a
seismograph's beacon), a Winlink gateway object that uses `\Q`, and quake
objects in a wording the test does not know.

**Cost:** the test is 0.7 s over the registry; the answer is kept per record
until `is_object` or the comment changes (once, for an object), so full
builds of the map rows (start, 15-minute audit) pay it once per object. Two
slots per record. A visitor who wants them ticks one box.

**Check:** `check_map_quake_objects` (8 real quake formats taken, 2 stations
and 5 other objects refused, Quakertown included; the row key; the badge
count; the endpoint's parameter and ETag; the page's default and filters);
fails 11 ways on v3.3.39.

**Addendum, v3.3.41** (same day, found checking v3.3.40 live): the new box
could not be ticked on a desktop, and neither could "Show suspect links",
since it was added in v3.2.165. The legend has `pointer-events:none` (v3.2.19,
so the map can be dragged under it) and `.leg-opt` never took the clicks back;
only the phone legend, opened with its button, set `pointer-events:auto`.
`.leg-opt` now does. `check_ui_audit` looked for the suspect box's markup, not
for whether it could be clicked; `check_map_quake_objects` item 6 fails on
v3.3.40.

## F-2026-12-05-03 — what reached the bridge aliases could not be listed in the panel

**Source:** operator, 2026-12-05: the Messages tab's menu should have a step
that shows what came to DMW and DMWGPT.

**Measured** (live `message_history`, 5 December): 20,487 rows. APRS
(station filter) 20,000, at its cap, covering 1.9 days; AI 79, Email 406 and
Telegram 2, covering up to 14 days. Every row to or from a `DMW*` alias, or one
of the old alias names, is in a non-APRS channel: `_build_channel_map` labels
every alias whether its bridge is on or not. The "Kept" view reads the newest
2,000 rows of all channels plus the AI channel on its own, so Email and
Telegram rows older than about 4 hours did not appear in it.

**Change, v3.3.42:** a "DMW services (14 days)" view in the menu.
`read_messages(services=True)` and `/api/messages?kept=1&services=1` give every
channel except APRS. The view does not take the live world feed, the same as
"Kept", and refreshes the same way. Admin panel only; the public page does
not serve messages.

**Cost:** one unindexed query over the table (~20k rows) when the view is
opened or refreshed, as the "Kept" view already does.

**Check:** `check_message_history` item 10; fails 3 ways on v3.3.41.

**Correction (F-2026-12-05-06):** "or one of the old alias names" was wrong
for `EMAIL`. It is the public APRS e-mail service's address, dropped as this
install's alias on 2026-11-29 (F-2026-11-29-01). All 406 Email-channel rows
were messages to it, so the view showed another service's traffic as DMW's.

## F-2026-12-05-04 — the pseudonym rule held only in the file, not in its history; the history is rewritten

**Source:** an entry written the same day named another station. Removing
that name from the history meant looking at the history.

**Measured, before the rewrite:**

- The pseudonym pass of 2026-10-19 changed the file but did not rewrite the
  history: the 185 stations it pseudonymised were still named in every
  earlier commit of `docs/`.
- After that pass, 30 more stations had been named in `docs/`, commit
  messages and a tag message. Nothing checked the rule.
- About 30 places in `docs/` quoted the operator's own words as the source
  of a finding.
- The operator's private e-mail address was in 322 commit author fields, in
  the old About credit line, in one check's fixture and in one finding.

**Changed, 2026-12-05, history rewritten with the operator's consent
(git-filter-repo, force push of `master` and all 321 tags):**

- every third-party callsign in `docs/`, in commit messages and in tag
  messages became its STNnnn pseudonym (STN187-STN216 added);
- the operator's quoted words became short neutral paraphrases;
- the private address became the GitHub noreply ID in author fields and
  credit lines, and an example address in the fixture and the finding;
- two GitHub release notes had the same callsign mapping applied.

Commit hashes changed from the first `docs/` commit onwards; tag names did
not. 603 commits (one became empty and was dropped). Code and test files
under `tools/` and `extensions/` still name some stations: they were outside
the agreed scope.

**Not in our control:** GitHub can still serve the old commits by hash until
it collects them, and any existing clone or fork keeps them. Only GitHub
Support can purge cached views.

**Check:** `check_findings_pseudonyms` fails on a callsign-shaped token in
FINDINGS.md that is not a pseudonym, our own, or a listed public source,
example or non-callsign; it fails 17 ways on the pre-rewrite file.

**Update, 2026-12-05 (same day), second rewrite:** the code is done too, at
the operator's word. 99 stations named in checks' fixtures, in comments of
`extensions/`, `station_db.py`, `web_gui.py` and `packet_parser.py`, and in
one placeholder of `static/index.html` were replaced across the whole history
(450 file versions; force push of `master` and every tag; one release note).
In code a pseudonym has to stay a callsign - fixtures are parsed and packet
fields are fixed-width - so it keeps the prefix and the suffix's length, and
the suffix starts with Q, which licensing authorities do not issue
(a three-letter suffix becomes Q and two letters). Outside `tools/` only comments and one placeholder
changed. Made-up calls and grid locators were left as they are. All 112
offline checks passed on the rewritten tree before the push.
`check_findings_pseudonyms` now holds the code to the rule as well; it fails
143 ways on the tree before this rewrite.

## F-2026-12-05-05 — the Messages tab was admin-only; the public page now has APRS and DMWGPT messages

**Source:** operator, 2026-12-05: the admin Messages page is useful to
everyone; asked for the APRS and DMWGPT messages to be opened on the public
page.

**Measured** (live `message_history`, 5 December, APRS and AI channels only):
49 messages carry an e-mail address and 30 carry a phone number. The numbers
are WhatsApp and SMS gateway traffic (`@+90...`, `From:+90...: ...`,
`Message to: +90... Status: reached`). The bridge channels (e-mail, Telegram)
are the service's own record of people who linked an address or a chat.

**Change, v3.3.43:** the public app serves `/api/messages` from its own
handler, `get_public_messages`, and the public WebSocket pushes the same copy:

- APRS and AI channels only. The bridge channels are never served, and
  `channel=` takes only `AI`.
- E-mail addresses keep only their domain (`•••@example.com`). Numbers with
  ten or more digits, not attached to a word or a decimal point, keep only
  their last two digits. Dates with times, frequencies (`144.800 144800`) and
  coordinates are not changed.
- Messages to or from a station that sent NOLOOKUP (any SSID) are left out.
  The search and the messages now read the opt-out file through one function,
  re-read when the file changes.
- Kept reads are cached for 15 s per query shape. Every visitor on a kept view
  refetches after a push, so the database is read at most once per 15 s for
  each shape.

On the page, the tab shows on the public page with Live, Kept and a new
"DMWGPT (14 days)" view. The About box's "see the messages" link opens that
view on both pages. "DMW services" and "Bridge events" are removed from the
public menu, not hidden, because Safari ignores `display:none` on an option.
A note above the table, and the About data note in both languages, say what
is masked and what is not shown.

**Cost:** the public page shows other people's messages that APRS-IS already
broadcast. A number written in an unusual form (fewer than ten digits, or
with dots) is not masked. A message to a person who is a bridge's allowed
recipient is labelled with that bridge and is not shown.

**Check:** `check_public_messages`; fails 13 ways on v3.3.42.

## F-2026-12-05-06 — a dropped alias kept its bridge label in the stored history: another service's traffic shown as DMW's

**Source:** operator, 2026-12-05: the EMAIL keyword had been changed, and it
is now someone else's service, not ours.

**Measured** (live `message_history`, 5 December): the 404 rows in the Email
channel are all messages to `EMAIL`, from 21 to 28 November. Messages to
`DMWEM` since then: 0 stored rows so far. The label is written when a message
is stored, from the channel map at that moment. `EMAIL` left the live map on
2026-11-29 (F-2026-11-29-01), but its rows kept "Email" for the rest of their
14 days. The DMW services view (v3.3.42, F-2026-12-05-03) therefore listed
them as this service's traffic.

**Change, v3.3.43:** the kept read (`_read_kept`, admin and public) relabels
each stored row from the live channel map, by its alias (the addressee for a
received message, the sender for a sent one). A row whose alias is no longer
mapped becomes APRS. It drops out of the DMW services view, and on the public
page it is shown as APRS traffic, masked. When the map is empty, before the
agent's first start, the stored labels are left as they are.

**Cost:** one dict lookup per row read; no write to the database. The old
rows go at the 14-day limit (by 12 December) as before.

**Check:** `check_public_messages` item 4. It fails twice with the relabel
turned off: the old row is not served as APRS, and the DMW services view still
shows it.

## F-2026-12-05-07 — a linked Telegram chat's message without a callsign was dropped without a word

**Source:** operator, 2026-12-05, looking at a station's DMWGPT and DMWTG
messages of 29 November in the Messages tab: had the services collided, and
had each done what it should?

**Measured** (journal, 2026-11-29, UTC). STN217-10 wrote `CQ` to DMWGPT at
16:09:41; the gateway answered in two parts and both were acked, and a QSL
at 16:10:41 was answered and acked. From 16:13:44 a Telegram chat not yet
linked was told how to link. `/bagla` at 16:13:55 got a code at 16:14:16,
and `LINK <code>` from the radio to DMWTG linked the chat at 16:15:16, with
a confirmation in Telegram. At 16:16:16 the linked chat wrote something with
no callsign in front: logged as "skipped ... no callsign prefix", nothing went
on air, and **nothing was said to the chat**. At 16:17:07 the radio's `CQ` to
DMWTG reached the chat. No collision: each message was handled by the alias it
was sent to, and DMWGPT saw neither DMWTG message.

**Change, v3.3.44:** the chat is told the form (TR/EN, with an example
callsign), and the drop is counted as a bridge event (`tg_noprefix`).

**Cost:** one Telegram message per such attempt, inside the linked chat's
hourly limit.

**Check:** `check_bridge_links` item 11; fails on v3.3.43 (nothing said).

## F-2026-12-05-08 — "Kept (14 days)" held 1.99 days of station-filter traffic and showed about 36 hours

**Source:** operator, 2026-12-05: "Kept (14 days)" covers 1.9 days, which
contradicts the label; either make the fourteen days real or note it. Two
DMW entries in the admin menu are one too many; DMW services alone says more.

**Measured** (live `message_history`, 5 December). The APRS channel was at its
20,000-row cap and covered 1.99 days, against 1,154 rows in the last 24 hours.
On 3 December from 13:00 to 01:00 UTC (APRS Thursday) it took 18,230 rows: a
net's check-ins (`N:HOTG ...`) copied to every member, one sender's check-in to
302 stations. So every Thursday the cap evicted the week. The view also read
only the newest 2,000 rows, about 36 hours, whatever was stored. Folding each
copy into its first row (same sender, same text, another recipient, within a
window of the first copy) leaves 2,190, 2,131 or 2,093 of the 20,000 rows for
600, 1,800 or 3,600 s: about 1,065 rows a day, ~15,000 for fourteen days.

**Change, v3.3.44:**

- A copy is stored once, with `fanout` counting its recipients (window
  1,800 s; APRS channel only; a retry to the same recipient and a later
  check-in are their own rows). The page shows `+N` beside the first
  recipient.
- A table from before the column is folded once, on its first write. On a
  copy of the live table: 20,001 APRS rows became 2,134 with their recipient
  count preserved, in 0.25 s.
- Cap 60,000 APRS rows (about 56 days at the measured rate; a bot loop of
  F-2026-09-27-01 size no longer reaches back into the fourteen days).
- The view reads fourteen days (up to 20,000 rows, gzip when the browser
  takes it), refreshes with `since` (reaching back one fan-out window so a
  copy still in progress comes back with its final count), and draws the
  newest 1,500 matching rows; the search covers all.
- The admin menu drops the separate DMWGPT entry: DMW services includes it.
  The public page keeps it, having no DMW services.

**Cost:** a check-in's other recipients are no longer stored, only their
number, so searching for one of them does not find it. The table grows from
~20,000 rows of mostly copies to ~15,000 of distinct messages; the first read
of a kept view moves ~15,000 rows (~2 MB, about a fifth of that gzipped)
instead of 2,000.

**Check:** `check_message_history` item 11; fails 7 ways on v3.3.43.

## F-2026-12-05-09 — earthquake Objects stored as stations: an artefact of the day the flag arrived, not an ingest fault

**Source:** measured 2026-08-27 and kept out of this file until the operator
chose to take it up (2026-12-05). Off Chiapas on 2026-07-19, 38 earthquake
Objects in one cell (EK34) passed every silence-sensor gate as distinct
operators, each quake under its own name; 36 such records carried
`is_object = 0` although their stored packet parsed as an Object, and two
byte-identical packets had been flagged differently. Not written up then
because the cause was not known, and a rule on quake symbols would have hidden
a leak in the Object exclusion itself.

**Measured** (live registry, 5 December). The flag is set by
`update_from_parsed` when the parser reports an Object sender; it arrived in
v2.9.3, deployed 2026-07-19 13:08 UTC, the day of the swarm. An Object first
heard before the deploy and silent before it (median lifetime 6.1 h) never
received a packet that would set the flag. Two identical packets, one record
from before the deploy and one from after, is what that looks like. The July
records themselves are gone (pruned 30 days after last heard since v3.3.30,
F-2026-12-03-04), so their timestamps cannot be re-read; what can be read:

- earthquake-shaped records heard in the last 30 days: 3,921 Objects flagged
  (2,655 with the `\!` symbol, 1,266 with `\Q`, the rest scattered); none
  unflagged;
- in the whole registry, a record named as the Object or Item its own packet
  carries, with the flag off: 4, all first heard in July, all real stations
  sending an Item under their own call (two repeaters, a digipeater, a
  tracker);
- the one quake service that sends positions rather than Objects (a Taiwanese
  station, one SSID per quake, 12 records) appears in 0 of 25,208 silence
  history rows over 14 days: its SSIDs share one base call, which the
  few-sites rule collapses.

**Change:** none. The ingest does not leak; the cause was the flag's own
start date. The registry pruning has since removed every record from before
it.

**Cost:** nothing; recorded so the July numbers are not taken for a live
fault.

**Check:** none new: no code changed. The Object exclusion is covered by the
existing silence checks.


## F-2026-12-06-01 — earthquake Objects from M4: on the map unasked, with the quake symbol

**Source:** operator, 2026-12-06, after the source sending `\!` (EMERGENCY)
for every Turkish tremor answered that it would keep its symbol and its
output as they are: show the quake objects with the quake symbol and hide
those below M4.0.

**Measured** (live registry, objects heard in the 30 days to 2026-12-06):

- 4,757 quake objects (`is_quake_object`, F-2026-12-05-02); the magnitude
  each states could be read from 4,634: 1,670 from M4.0, 2,964 below.
- The 123 without one all come from one worldwide service whose stored
  comment is its status text, not the quake.
- The `\!` source: 1,913 objects in 30 days, 417 in the last 7; every one
  entered APRS-IS from a server (`last_gate` T2...), none through an RF
  iGate. That does not show it is not also sent on RF: the internet copy
  arrives first, and a gated RF copy would be dropped as a duplicate.
- Formats read: `M2.9`, `EQM=3.4`, `ML 2.0`, `MAG:3.5`, `Magnitud 2.6`,
  `Earthquake 5.4` / `Earthquake M5.1`, `Seismos 1.1R`, the QUAKE feed's
  `Q 4.4 69.317km`. Range read: M0.2-M7.5.

**Change, v3.3.45:** `quake_magnitude()` reads the stated magnitude (one
digit before the point, so a year is not one); map rows of quake objects
carry `quake_mag`. `QUAKE_MAP_MIN_MAG = 4.0` in station_db and the page: from
there a quake object is shown without the legend box, and counted in the
badges (`/api/clusters?quake_obj=0`). On the map every quake object is drawn
with `\Q` whatever symbol it was sent with, and its popup gives the
magnitude. The legend box now reads "Show earthquake objects below M4" and
adds the smaller ones and those with no readable magnitude. The station
list, search and the per-station page still show the symbol as sent.

**Cost:** about 55 more markers worldwide at a time (1,670 in 30 days, each
on the map for its 24 h); none from the `\!` source below M4. A quake object
whose magnitude cannot be read stays hidden.

**Check:** `check_map_quake_objects.py` item 7 (each stored format's
magnitude, a year refused, `quake_mag` on the row, an M5.4 counted and an
M2.9 not with `quake_obj=0`, the page's threshold equal to station_db's,
`mapIcon` drawing `\Q`). Fails 7 ways on v3.3.44.


## F-2026-12-06-02 — the visitor report: 14 days only, the August log kept past the promise, a backup scanner in the hits

**Source:** operator, 2026-12-06, reading the report's "unique visitors per
day" chart as four calendar days (15-17 Aug and the current day).

**Measured** (VPS, `/usr/local/bin/aprs-stats`, `/var/log/apache2`):

- The report read only a one-off August backfill log and the current log;
  the 14 rotated logs (`.1`, `.2.gz` .. `.14.gz`) were skipped, so the chart
  jumped from 17 Aug to the current day. 18 Aug - 21 Nov 2026 had already
  been deleted by logrotate (`rotate 14`) and cannot be recovered.
- The site's data section says visits to the site are "Kept 14 days". The
  August backfill (raw lines, shortened addresses) had been on disk since
  2026-08-17, three and a half months against that sentence.
- 23-25 Nov (68k, 114k, 69k hits against ~1.7-6.6k on other days) is one
  /24 network asking for 7,668 guessed backup paths (`/backup.zip`,
  `/db.sql`, `/site.tar.gz` ...): 243,490 GETs from 23 to 30 Nov, all 404 or
  the HTTP-to-HTTPS redirect except 108 for `/` and the map library. Nothing
  was served that should not be. Visitor counts stayed normal (one browser
  string, one visitor a day).
- Internet Archive captures (operator's guess for peaks): 13 requests from
  its networks on 30 Nov, 15 on 6 Dec, none in the August log; not a cause.

**Change (server, not in this repository):** `aprs-stats` reads the rotated
logs. The operator chose to keep only per-day counts beyond 14 days, not raw
lines: `/usr/local/bin/aprs-stats-daily` (run first by `aprs-stats`) counts
each finished day once with the report's own goaccess options, unique
visitors, hits, top 10 paths and hosts, no address or browser string, into
`/var/lib/aprs-stats/daily.json`, and draws `/stats/history.html`. The
August log was reduced to its counts (140/203/168, two partial days) and
deleted with the operator's consent. The report and the history page wear
the aprsagent.com family theme (`/var/www/stats/assets/stats.css`,
`stats.js`, via goaccess `--html-custom-css/js`) with a bar linking Panel,
Rapor and Geçmiş.

**Cost:** ~1 KB a day of counts; ~20 s CPU on the first run, ~1-2 s a day
after; the report itself still covers 14 days.

**Check:** none in this repository (server scripts). Verified by numbers:
the stored days equal the report's per-day values (e.g. 02 Dec 148/1,719).


## F-2026-12-06-03 — the panel's Stats button opened a new tab

**Source:** operator, 2026-12-06: wanted to move between the admin panel and
the report by links.

**Measured:** v3.2.157's button called `window.open('/stats/','_blank')`;
the report had no way back to the panel, so every visit left a report tab.

**Change, v3.3.46:** `#btn-stats` is a plain link to `/stats/` in the same
tab, still shown only where `/stats/` answers; the report's family bar
links back (F-2026-12-06-02).

**Cost:** none; middle-click still opens a tab.

**Check:** `check_stats_link.py` item 3 now requires a same-tab link; fails 2
ways on v3.3.45.


## F-2026-12-07-01 — a sign-off acked on purpose looked like a missed message in the Messages tab

**Source:** operator, 2026-12-07: "73" among the gateway's received
messages, with no reply after it; was that a rule?

**Measured** (live `message_history` and journal, 14 days): 29 messages to
DMWGPT, 3 of them bare sign-offs: one "QRT" on 4 Dec and one "73" on 6 Dec
that its sender sent twice, 3 minutes apart, under the same message number.
The journal has "a sign-off, acked, not answered" for both; the repeat was
acked again (the duplicate path acks before anything else). The rule is
F-2026-11-25-01 (v3.3.17). The ack is not a message and is not stored, so
the tab showed the row with nothing after it.

**Change, v3.3.47:** a received gateway message the gateway leaves
unanswered on purpose carries `noans` ("signoff" or "auto"), set by the
gateway's own `_not_for_answer`, on the live stream and on stored rows read
for the kept views; the Messages tab draws a small "acked · no reply" /
"ack'lendi · cevapsız" label with the reason as its tooltip. Public view
included: it shows the same channel.

**Cost:** one regex test per received gateway message (about 20 a day,
a few hundred in a 14-day view); no stored column.

**Check:** `check_noans_label.py`, fails 7 ways on v3.3.46.


## F-2026-12-11-01 — the QSO Ready Game site logged whole addresses, outside the visitor report

**Source:** operator, 2026-12-11: "we will see who plays the game in the
site stats now, won't we?"

**Measured** (VPS, `/var/log/apache2`): `qsoready.aprsagent.com`, set up on
2026-12-10, logged to its own `qsoready-access.log` in Apache's combined
format: whole IP addresses, and a file the report never reads. 870 lines on
its first day: 104 page loads (200), 762 refused (403), almost all scanners
asking for `/.env`, `/.git/config` and the like; the vhost serves only the
game page. The landing's promise (visits kept 14 days, addresses shortened
before they reach the disk) did not hold for this site.

**Change (server, not in this repository):** the vhost's `CustomLog` is the
landing's: `"|/usr/bin/python3 /usr/local/bin/aprs-anonlog" vhost_combined_lang`.
New visits go to `aprsagent_access.log` with the address shortened and are
in `/stats/` and the per-day counts, under their own virtual host. Seen
working: a request at 23:44 landed as `qsoready.aprsagent.com:443 x.x.x.0`.

**Not done:** rewriting the first day's file (shorten its addresses, add its
lines to the report) was refused by the session's automatic permission
check. It and the site's error log keep whole addresses until logrotate
removes them (14 days), unless the operator runs it.

**Cost:** none; one more virtual host in the report.

**Check:** none in this repository (server config).


**Correction, 2026-12-11 (F-2026-12-11-01):** the first-day conversion ran
later the same day at the operator's word: its 870 lines are in the report
under their own virtual host, and the site's access and error files hold no
whole address.


## F-2026-12-11-02 — the shared Apache error log and the default access log kept whole addresses

**Source:** operator, 2026-12-11, after F-2026-12-11-01: why is the error log
still open?

**Measured** (VPS): the privacy note says the full address "is in no file".
Two shared files broke it. The main `error.log` (every vhost without its own
ErrorLog: the landing, the map, admin, the SDR, the catch-all) wrote each
refused request with the client's whole address, 503 such lines in the live
file alone. `other-vhosts-access-log.conf`, Debian's default, logged every
vhost without its own CustomLog to `other_vhosts_access.log` in full:
admin.aprsagent.com, the SDR, the catch-all and the old duckdns names. fail2ban
reads neither (its jails are sshd and postfix-sasl), so nothing depended on
the whole address.

**Change (server, not in this repository):** `conf-enabled/aprs-privacy-logs.conf`
replaces the Debian default: `ErrorLog` through a new `/usr/local/bin/aprs-anonerr`
(every IPv4 address in the line loses its last octet, a peer's IPv6 keeps its
/48) and the default `CustomLog` through `aprs-anonlog`, which now takes its
output file as an argument. The game site's own error file was dropped for
the shared one. 150,095 lines in the existing error and default-access files
(rotated ones included) were rewritten the same way; a scan finds no whole
address left. Seen working: a refused request logged as `[client x.x.x.0:port]`.

**Cost:** one more small writer process (about 9 MB). The default files also
serve another user's app on this server: its addresses in these
shared files are shortened too; the sites with their own logs (elm-iptv,
piyano-nota) are untouched.

**Check:** none in this repository (server config).


## F-2026-12-11-03 — an answer from the gateway stopped the feed; questions went missing from the history or showed after their answers

**Source:** operator, 2026-12-11: an answer to STN030 in the Messages tab with
no question before it; then, that questions show after their own answers; then,
that the gateway's user count must be short by the same.

**Measured** (journal, packet log, `message_history`, v3.3.47):

- The gateway was a blocking extension: `ExtensionRegistry.broadcast` awaited
  its `handle()`, so the whole feed (logger, station registry, silence
  detection, the panel) waited for every answer, the model call and the 5 s
  between parts included. On 2026-12-09 20:50:58 UTC that was 13 s: the packet
  log has one line between :58 and 20:51:11, then 1,114 in one second.
- The panel's log queue holds 2,000 writes (two per printed line) and drops the
  oldest. The burst overflowed it and took the question and the answer's second
  part with it. Message history and the gateway's user tally are fed from that
  queue, so neither saw them. In the 14 days the journal and the history both
  cover, 4 rows were missing: the 2026-12-09 pair and a question and a part
  from STN249-10 on 2026-12-07.
- A question that did survive was stored when the logger saw it, after the
  answer: 22 of 36 stored questions were 4 to 32 s late, so the tab showed
  them below their answers.
- Unrelated to the gateway, the packet log has a burst of over 400 lines in one
  second about every 9 minutes (82 in 1.7 days): something else stalls the
  feed for several seconds. Not investigated; after this change it can only
  cost the display, not the record.

**Change, v3.3.48:** the gateway runs beside the feed (spawnable) behind its own
FIFO lock, so its packets still go one at a time in arrival order and a failure
still marks it broken; the registry holds references to running tasks.
`_QueueWriter` copies message lines to a separate deque (20,000) that the
history reads instead of the display queue.

**Repaired data:** the 4 missing rows were inserted with the times the gateway
logged; the two questions were added to the user tally (184 -> 186); the 22
late questions were moved to the gateway's receive time (old values kept on
the server in `/root/msg-ts-fix-20261211.json`). Losses before 2026-11-26, the
start of the journal, cannot be found; the tally (since 2026-09-18) may still
be short by those.

**Cost:** the gateway's work no longer delays anything else; a question that
arrives while an answer is being made waits for it as before. One task per
packet for the gateway (about 85 a second, most return at once).

**Check:** `check_gateway_beside_feed.py`, fails 3 ways on v3.3.47.


## F-2026-12-11-04 — the About panel's link to the messages was hidden on the public map

**Source:** operator, 2026-12-11: the admin About panel's "see the messages"
link should be on the public one too, now that the messages are public.

**Measured:** the link's code already served the public page (DMWGPT view,
since v3.3.43), but a CSS rule from v3.2.128, written when the Messages tab
was admin-only, still hid it there (`body.public #about-gw-link{display:none}`).
Seen on map.aprsagent.com: the link present and `display: none`.

**Change, v3.3.48:** the rule is gone; the link opens the public DMWGPT view.

**Cost:** none.

**Check:** `check_public_messages.py` item 6, fails on v3.3.47.


**Correction, 2026-12-11 (F-2026-12-11-03):** the periodic bursts were not
the feed stalling for a few seconds. They were reconnects after the
connection had been silent for one to two minutes. See F-2026-12-11-05.


## F-2026-12-11-05 — over IPv6 the full feed lost about a tenth of all packets

**Source:** operator, 2026-12-11: investigate the stall about every
nine minutes left open in F-2026-12-11-03.

**Measured** (VPS, packet log, `ss`, ping):

- Every burst was a new login. Over the six hours to 00:24, 28 logins
  went to a different server each time. Before each one the feed was
  silent for about 60 s, ending with the server closing the connection,
  or for 125 s (the 120 s read deadline plus the 5 s retry). The packet
  log has no line for 10.0% of that time.
- It was not the agent. A once-a-second watch on the socket
  (00:34:33 to 00:35:31) showed an empty receive queue and
  `bytes_received` standing still for 58 s while the event loop ran.
  Nothing arrived.
- It was IPv6. Logins per day from 2026-12-03 to 2026-12-10 were
  39, 124, 128, 120, 116, 15, 1, 105. Every server address in the
  unstable runs was IPv6. The two daily runs from 2026-12-08 03:31 and
  2026-12-09 03:31 happened to resolve to IPv4, and each held one
  connection for 24 hours. During the stall at 00:51:59 an IPv6 ping
  from the host to a public resolver lost 17 s in a row. An IPv4 ping
  beside it lost nothing in 986 s.
- The servers are in different networks and countries. The Telegram
  long poll timed out in the same minutes. The fault is the host's IPv6
  path, not APRS-IS.

**Change, v3.3.49:** new setting `ip_family` (`any`, `ipv4` or `ipv6`;
default `any`). It sets the address family for the main feed's connect
and the side feed's lookup, and a change to it needs Stop and Start. The
live config is set to `ipv4`.

**Cost:** none on IPv4. The other outbound connections (Telegram, AI
providers) still use IPv6 where offered, and they meet the same drops.
A host-wide IPv4 preference (`gai.conf`) would cover them; it was not
made. Reporting the IPv6 drops to the hosting provider is the operator's
call.

**Check:** `check_ip_family.py`, fails 6 ways on v3.3.48.
