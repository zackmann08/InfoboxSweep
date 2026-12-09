# InfoboxSweep

A Wikipedia bot that removes stale infobox requests. It goes through every
talk page in
[Category:Wikipedia articles with an infobox request](https://en.wikipedia.org/wiki/Category:Wikipedia_articles_with_an_infobox_request)
and all its subcategories, however deep. For each one it checks the article
the talk page belongs to. If the article already has an infobox, it takes the
request off the talk page:

```diff
 {{WikiProject banner shell|class=Start|
-{{WikiProject Film|needs-infobox=yes}}
+{{WikiProject Film}}
 }}
```

It has two tasks, each with its own command and report page, that work the
same way:

| Command | Requests | The article must have | Report page |
|---|---|---|---|
| `infoboxsweep` | [Category:Wikipedia articles with an infobox request](https://en.wikipedia.org/wiki/Category:Wikipedia_articles_with_an_infobox_request) | an infobox | [User:ZackBot/InfoboxReport](https://en.wikipedia.org/wiki/User:ZackBot/InfoboxReport) |
| `imagesweep` | [Category:Wikipedia requested photographs](https://en.wikipedia.org/wiki/Category:Wikipedia_requested_photographs) | a photograph of its subject (see [Photograph requests](#photograph-requests-imagesweep)) | [User:ZackBot/ImageReport](https://en.wikipedia.org/wiki/User:ZackBot/ImageReport) |

Both take the same commands (`tree`, `check`, `run`) and options. Most of
this README describes `infoboxsweep`; everything in it applies to
`imagesweep` too, with photographs for infoboxes.

**Every run is a dry run unless you add `--live`.** A dry run reads
Wikipedia, saves nothing, and writes every edit it would have made to a text
report in `out/`.

## Quick start

Needs Python 3.11 or later.

```bash
python -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# What's in the category tree?
infoboxsweep tree

# One article: does it have an infobox, and what would come off its talk page?
infoboxsweep check "Joe Bloggs"

# Dry run over the first 200 talk pages: nothing is saved
infoboxsweep run --limit 200

# Dry run over the whole tree
infoboxsweep run

# The same for photograph requests
imagesweep tree
imagesweep check "Ohio Statehouse"
imagesweep run --limit 200
```

Set up `user-config.py` (see [Going live](#going-live)) even for dry runs:
then the User-Agent names `User:ZackBot`, as Wikimedia's
[User-Agent policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
asks. Without one, a dry run still works, but anonymously, and Wikimedia
rate-limits anonymous requests much more strictly.

## What a run does

### 1. Walk the category tree

The bot reads the root category, then each of its subcategories, then
theirs, all the way down, and lists every page in any of them **once**:

- **De-duplication.** A talk page in several categories (say, both a film
  and a biography category) is checked once. The report says how many
  repeat listings were dropped.
- **Loops.** Each category is read once, however many parents it has, so a
  category that is (through others) its own subcategory can't make the walk
  go round for ever.
- **Stray categories.** Only subcategories with "infobox" in their name are
  followed. Every real one has it ("Film articles needing infoboxes",
  "Wikipedia requested infoboxes in …"). One without it was most likely put
  in the tree by mistake, and could lead the bot into thousands of pages that
  never asked for an infobox, so it isn't followed and is listed for manual
  review instead.
- **Categories left out.** Some categories are skipped on every run:
  for `infoboxsweep`, [Category:Law articles needing an infobox](https://en.wikipedia.org/wiki/Category:Law_articles_needing_an_infobox),
  whose pages need sorting out by hand (`excluded` in
  [`infoboxsweep/tasks.py`](infoboxsweep/tasks.py)). The walk doesn't go
  into a left-out category or its subcategories, and every talk page in
  them is left out of the run, even one that's also in another category.
  `--exclude-category TITLE` (repeatable) leaves out more for one run. The
  report lists them, and how many pages were left out with them.
- **A ceiling.** The walk stops at 10,000 categories, far more than the tree
  has, and says so as an error.

`infoboxsweep tree` does only this, and prints what it found; `--list` prints
every category and page too.

### 2. Check the article

Category members are talk pages. For each, the bot checks the article it
belongs to (`Talk:Foo` → `Foo`), not the talk page
([`infoboxsweep/infobox.py`](infoboxsweep/infobox.py)).

Transcluding [Template:Infobox](https://en.wikipedia.org/wiki/Template:Infobox)
isn't enough. Other templates are built on it too, such as
{{External media}}, some sidebars and side boxes, so an article can
transclude it with no infobox at all. Beat Generation, Sayfo and Virgil Fox
all do. So the article **has an infobox** only if both of these hold:

1. **An infobox is called in the lead section**, the wikitext above the
   first heading, where an article's infobox goes. That's a template whose
   name starts with "Infobox" ({{Infobox person}}, {{Infobox settlement}}, …),
   one that redirects to such a template ({{Film infobox}} → {{Infobox
   film}}, looked up on the wiki), or one of the infobox families named
   otherwise: the taxoboxes, {{Chembox}}, {{Drugbox}} (`INFOBOX_FAMILIES`).
   Calls in comments or `<nowiki>` don't count, nor does {{Infobox
   requested}}. Nor does {{Infobox designation list}} ({{Designation
   list}}, or any other name for it): it lists a place's heritage
   designations, as on Gosford House, and isn't the article's infobox. Nor
   does {{Infobox Chinese}} ({{Chinese}}, or any other name for it), a box
   of a name in Chinese scripts and romanizations. An article whose only
   "infobox" is one of these has none (`NOT_INFOBOXES`).
2. **It renders.** The article transcludes Template:Infobox or
   [Module:Infobox](https://en.wikipedia.org/wiki/Module:Infobox), which
   nearly every infobox is built on, or
   [Template:Infobox3cols](https://en.wikipedia.org/wiki/Template:Infobox3cols) or
   Module:Infobox3cols, which some are built on instead (such as
   {{Infobox football biography}}, on Len Capewell), or one of the families
   (`INFOBOX_PAGES`), as MediaWiki reports.

| The article | Verdict |
|---|---|
| Calls an infobox in its lead, and it renders | has an infobox: the request comes off |
| Calls no infobox (even if it transcludes Template:Infobox through something else) | no infobox: the request stands |
| Calls an infobox in its lead that doesn't render (a broken or missing template) | manual review |
| Calls an infobox only further down | manual review: is it the article's infobox, or one for a section? |

The bot asks MediaWiki what 50 articles transclude in one request, and for
those that render an infobox without calling one by name, which of their
lead templates are redirects, in another.

### 3. Take the request off the talk page

A talk page asks for an infobox in one of three ways, and the bot removes
each it finds:

| On the talk page | What the bot does |
|---|---|
| A WikiProject banner's parameter: `needs-infobox=yes`, or `needs_infobox`, `infobox`, `infobox-needed`, … (`REQUEST_PARAMS` in [`infoboxsweep/request.py`](infoboxsweep/request.py)) with any value that means yes (`yes`, `y`, `true`, `1`, …) | removes the parameter, leaving the rest of the banner as it was |
| `{{Infobox requested}}`, or any of its redirects (read from the wiki) | removes the call, and its line if nothing else was on it |
| The category itself, added by hand: `[[Category:Wikipedia articles with an infobox request]]` or any category in the tree | removes the link |

A parameter saying `no`, or left empty, asks for nothing, and is left alone.

### 4. Check the result with MediaWiki, then save

Before saving, the bot has MediaWiki parse the talk page as it would be
after the edit (`action=parse`, which saves nothing), and checks which
categories it would be in. If it would **still** be in a request category,
the request comes some way the bot doesn't know about, so the bot leaves the
page alone and lists it for manual review. Dry runs do this check too.

Edit summaries say what was removed and why, and link the bot's approval:

```wikitext
Removing infobox request (needs-infobox=yes from {{WikiProject Film}}): [[Example]] has an infobox ([[Wikipedia:Bots/Requests_for_approval/ZackBot_10|ZackBot 10]] - [[User:ZackBot/InfoboxReport#False_positives|false positive?]])
```

Every summary ends with a link to the task's approval, and "false positive?",
a link to the False positives section of the task's report page:
User:ZackBot/InfoboxReport#False_positives, or
User:ZackBot/ImageReport#False_positives for `imagesweep` (or that of
`--report-page`). The bot doesn't make that section: add it to each report
page by hand, below the bot's sections.

### Articles that are redirects

If the article is a redirect, as with Talk:Felubakshi, there's no article to
have an infobox or a photograph, so the bot takes the request off the talk
page without checking anything else. That goes for both tasks, and for any
request, even one asking for something particular. The usual checks still
apply: the bot must find the request, `{{bots}}`/`{{nobots}}` is respected,
and MediaWiki must say the talk page leaves the request categories. The
edit summary says where the article redirects:

```wikitext
Removing infobox request (needs-infobox=yes from {{WikiProject Film}}): [[Felubakshi]] is a redirect to [[Phulbari]] ([[Wikipedia:Bots/Requests_for_approval/ZackBot_10|ZackBot 10]] - [[User:ZackBot/InfoboxReport#False_positives|false positive?]])
```

The local report counts these separately ("article is a redirect").

### Pages for manual review

The bot never guesses. These are listed for a human, on the report page and
in the local report:

- the article doesn't exist;
- the article calls a template named `Infobox …` but doesn't transclude
  Template:Infobox or Module:Infobox (the template may be broken or missing);
- the article has an infobox, but the bot couldn't find the request on the
  talk page, which is still in a request category;
- after the bot's change the talk page would still be in a request category;
- the page in the category isn't a talk page (the request is on the article
  itself, where the bot doesn't edit);
- the bot already took a request off the talk page in the last six months,
  and it's back (see [Safeguards](#safeguards));
- a subcategory without "infobox" in its name (not followed);
- any error, such as a failed save.

These are only **skipped**, and listed in the local report:

- the talk page is gone, or is a redirect;
- the talk page excludes the bot with `{{bots}}` or `{{nobots}}`;
- the talk page no longer asks for an infobox (it was fixed after the
  category was listed: MediaWiki updates category listings a little after an
  edit).

Articles **without** an infobox are just counted: their request still
stands.

## Photograph requests (imagesweep)

`imagesweep` does for
[Category:Wikipedia requested photographs](https://en.wikipedia.org/wiki/Category:Wikipedia_requested_photographs)
what `infoboxsweep` does for infobox requests: it walks the whole tree, every
subcategory however deep ("Wikipedia requested photographs in Ohio", "… of
people", and so on), lists each talk page once, checks the article, and takes
the request off the talk page when the article already has what was asked
for. Subcategories are followed if their name has "photograph", "photo",
"image" or "picture".

### How the bot decides an article has a photograph

Not every image will do. The {{Commons category}} icon, a locator map, a
flag or a logo is not a photograph of the article's subject. The bot looks
at **one image only: the article's lead image**, and asks three questions
about it ([`infoboxsweep/photo.py`](infoboxsweep/photo.py)).

**1. Which image? The one MediaWiki picks as the lead image.** MediaWiki's
[PageImages](https://www.mediawiki.org/wiki/Extension:PageImages) extension
chooses one image to represent each article: the image shown in search
results, link previews and the Wikipedia apps. On the English Wikipedia it
picks only from the **lead section**, above the first heading, which is where
the infobox and any top image are. It never picks images marked
`notpageimage`, as icons in navboxes, maintenance templates and
{{Commons category}} are, and it prefers bigger images nearer the top. The
bot reads its choice from the page's properties, 50 articles to a request:
`page_image_free` for a free image, or failing that `page_image` for a
non-free one. That puts your rule of thumb into practice: an image further
down the article never counts, and an article with no lead image has no
photograph.

**It must be the article's own.** The lead image is only counted if the
lead section's own wikitext names it: in the infobox's `image =`, a
`[[File:…]]` link, `{{Multiple image}}` and so on. The lead-image picker
also takes images that templates in the lead bring in, such as a sidebar's:
on Ted Raicer, whose infobox has no image, it took the `{{Wargaming}}`
sidebar's picture. An image that isn't named in the lead comes from a
template like that, and doesn't count: no photograph, and the request
stands. One exception: an infobox that fetches the subject's own photo from
Wikidata, `image = {{#statements:P18}}` (or `{{#property:P18}}`, or a
Wikidata module asked for P18), as on Vivienne Anderson (academic), doesn't
name the file but does show the article's photo, so it counts.

**With an infobox, the photo must be the infobox's.** If the lead has an
infobox, the lead image must be in it: named in one of its parameters, or
fetched from Wikidata there. A picture beside an infobox that has no image
is often of something connected to the subject, not the subject: Horst H.
Baumann's *Laserscape Kassel*, William Brown's Badge of Military Merit,
Frank D. Yuengling's mansion. Such a page goes to **manual review** ("the
infobox has no image; the lead image … is a separate picture beside it: is
it of the subject?"). An article **without** an infobox is unaffected: a
picture in its lead counts, as before. (An `{{Infobox designation list}}`
or `{{Infobox Chinese}}` isn't an infobox for this.)

**A biography's photo must name its subject.** If the talk page marks the
article as a biography (a `{{WikiProject Biography}}` banner, or a request
for photographs of people, `{{Image requested|people of Spain}}`), the
lead photograph should be of the person. The bot can't see what a picture
shows, but a portrait almost always names its subject: in its file name
(`Peter Strzok.jpg`, or run together, `StrzokPeter.jpeg`) or its caption,
in the infobox or the `[[File:…]]` link. If neither names them (any word of
the article's title, without a parenthetical, particles such as "de" or
"van", or accents), the page goes to **manual review** ("the article is a
biography, but its lead image … doesn't name Francisco Almenar …"). Francisco
Almenar's infobox shows *the Automobile Pavilion*, a building he designed;
others show a church, a theatre, a pub, a bottle of wine. A name doesn't count where the
file name or caption says the picture is of a *thing*: `Charles E. Miller
Library.jpg`, `FRANK D. YUENGLING MANSION`, a grave, a statue, a monument, a
medal (`THING_WORDS`), unless the thing-word comes after "at", "in", "with"
… (where they are: "Joseph Osmundson at the National Book Awards") or is
part of their own name (Arthur Church). So does a picture of their *work*:
a model, plan, drawing, sketch, design, fresco or sculpture, a cartoon,
caricature, illustration, engraving or lithograph, or anything
the file name or caption gives as theirs, in the possessive, as in Géza
Maróti's "Géza Maróti's plan of Atlantis mock-up" or "Mary Davys' comedy"
(but not "Peter Strzok's official portrait", or a portrait, photo or
likeness of theirs), or *by* them, as in Jean Combaz's "Église Sainte-Suzanne
in Schaerbeek, designed by Combaz" (but not a self-portrait). Thing-words
count in the languages files are often named in too: *église*, *Kirche*,
*palazzo*, *Grab*, *château* … So do their writings (a report, handbook,
pamphlet, catalogue), and the possessive counts for two names together:
Augustus Constantine Sinclair's lead image is captioned "… which reprinted
Sinclair and Fyfe's report". An "at" or "in" only says where the subject is
when it comes after their name ("Joseph Osmundson at the National Book
Awards"); before it ("Jamaica at the Colonial and Indian Exhibition … Sinclair
and Fyfe's report") the whole caption counts. And the file's Commons
categories count for a biography: a file in a category of book covers, title
pages, posters, album covers, buildings, churches, graves, statues,
monuments, memorials, plaques, sculptures, stamps or coins ("1886 book
covers") isn't of the person. Nor is a file whose Commons description says, in
its first sentence, it's *by* them (their name straight after "by", give or
take initials: not "taken by myself of Joe Phillips"): George Newport's lead image is described as "'On the Impregnation
of the Ovum in the Amphibia' by George Newport" (and captioned "Plate from
…": plates, figures and specimens are things too). Such a picture goes to review as "of
something else". One exception for pictures that don't name them: the photo
is the subject's if it's their Wikidata item's image (P18), whatever it's
called, which covers names in other scripts and photos of events. That
exception doesn't save a picture of a thing: Charles E. Miller's Wikidata
item has his library for its image too. Measured on the 650 edits of the trials, this sends 12 to review,
nine of them pictures of something else.

**2. Is it a photograph?** The bot reads the file's name, type and size
(50 files to a request, from here or Commons):

| The lead image | Verdict |
|---|---|
| Its name has a word that says it isn't a photo: `map`, `locator`, `location`, `flag`, `logo`, `wordmark`, `icon`, `seal`, `emblem`, `insignia`, `crest`, `coat of arms`, `signature`, `symbol`, `diagram`, `chart`, `plan`, `placeholder`, `silhouette`, `replace this image`, `screenshot`, `cover`, `poster` … (`NOT_PHOTO_WORDS`) | no photograph |
| An SVG, or not an image at all (a video, a PDF, a sound file) | no photograph: photographs aren't SVGs |
| Under 200 pixels on its longer side | no photograph: an icon |
| A PNG or a GIF | **manual review**: these are mostly screenshots, scans and drawings, but sometimes photographs |
| A JPEG (or TIFF, WebP, HEIF) | a photograph |

Words are matched whole, so "Mapperley Park.jpg" isn't a map. A scan of a
document isn't a photograph either: certificate, register, letter,
manuscript, score, newspaper, obituary, programme and the like, and Dutch and
German document words inside compounds (`overlijdensaangifte`, a
registration of death, as on Gerrit Jan van Eijken; `Urkunde`;
`geboorteakte`) (`NOT_PHOTO_WORDS`, `DOCUMENT_STEMS`).

The file's own categories count too, Commons's for a file there, as
Wikipedia reports them with the file's type and size (no extra request).
A file in a category of signatures, logos, coats of arms, maps, documents,
insignia, emblems, cartoons or caricatures isn't a photograph, whatever it's called: Yuta
Shimozawa's infobox image, `File:Yuta Shimozawa2.jpg`, is filed under
"Signatures of people from Japan". Categories of photographs of such things
("Photographs of the national flag of Cyprus") don't count, nor do posters,
album covers and screenshots.

**Free or not doesn't matter,** unless the request says so. A non-free
(fair-use) photograph counts as much as a free one, and the evidence in the
report says "non-free", so it can be told apart. But if the request asks
for a free photograph, `{{Photo requested|free=yes}}`, and the lead
photograph is non-free, the page goes to **manual review**.

So the bot removes a request only when the article's lead image, chosen by
MediaWiki from the top of the article or its infobox, is a full-size
JPEG-type file whose name doesn't say it's a map, flag, logo or the like.
That it shows the subject itself is taken from it being the lead image: what
editors put at the top of the article, or in its infobox, to show what the
article is about. `imagesweep check "Title"` shows the verdict, and why, for
any article.

**What "no photograph" means.** If the lead image is a map, a flag or an
icon, or there's none, the request still stands: the page is counted, not
changed and not listed.

### Strict mode (`--strict`)

`imagesweep run --strict` leaves more to a human. It isn't the default.

- **Events.** An article whose title starts with a year ("2019 West Pokot
  landslide", "2022 FAI Women's Cup final") always goes to review: a
  photograph is as often of a venue, or of something like the event, as of
  the event itself.
- **Biographies,** by the talk page (as above) or by Wikidata (the subject
  is a human, P31 Q5): the request comes off only if the lead photograph is
  the subject's own Wikidata image (P18), and its file name or caption
  doesn't say it's of a thing. Otherwise it goes to review ("… isn't Doc
  Kauffman's Wikidata image (strict mode) …").
- Everything else is as without it.

Measured on the 650 edits of the trials, of which 38 were marked bad or
doubtful:

| | Edits made | Bad or doubtful still made | Others sent to review |
|---|---|---|---|
| Default | 594 | 11 | 29 |
| `--strict` | 457 | 1 | 156 |

`imagesweep check --strict "Title"` shows what a strict run would decide.

### Requests for something particular

Some requests aren't for just any photo. Kurt Cobain's talk page has
`{{Photo requested|musicians|people of Washington|reason=Current image and all
other alternatives are very blurry and low-quality.}}`: the article has a
photo, and the request is for a better one. A lead photo doesn't meet such
requests, so the bot leaves them alone and lists the page for manual review,
saying what was asked for.

The request templates are {{Photo requested}}, the usual one, with all its
redirects ({{Reqphoto}}, {{Needs photo}}, {{Photo request}} and the rest,
read from the wiki), and {{Image requested}}, a separate template. On
these:

- **Unnamed values are topics** when they match one of the tree's topic
  categories: `musicians` and `people of Washington` put the page in
  "Wikipedia requested images of musicians" and "… of people of
  Washington". The bot takes the topics from the tree it walked: what comes
  after "of" or "in" in each category's name. An unnamed value that matches
  none, such as `{{Photo requested|the interior}}`, is read as a description
  of what's wanted, so the page goes to review. (With `--page` there's no
  tree, so unnamed values are all taken as topics; the MediaWiki check
  before saving still applies.)
- **`of=` and `in=` go to review.** `of=the 1932 building` asks for a
  photograph of something in particular, and `in=Ohio` (or `in1=` …
  `in21=`) for one taken in a particular place. The bot can't check that the
  lead photograph shows, or was taken in, either, so it doesn't assume it:
  the page goes to manual review, saying what was asked for, as in
  "{{Photo requested}} asks for a photograph taken in Ohio (in=Ohio), which
  the bot can't check the lead image is". An empty `in=` or `of=` asks for
  nothing.
- **Other named values** ask for nothing in particular if they are topic
  categories (`1o=`, `1r=` … `3r=`), that the photo be free (`free=yes`: met
  by a free lead photo; with a non-free one, the page goes to review), or
  how the box is shown (`small=`, `collapsed=`, `date=`, `nocat=`,
  `category=`). Any other, such as `reason=`, says what's wanted, and sends
  the page to review.

On a banner, a parameter such as `|photo-details=the dome at night` next to
`|needs-photo=yes` does the same.

### What it takes off the talk page

The same three kinds of request as for infoboxes: a banner parameter saying
yes (`needs-photo`, `needs-image`, `image-needed`, `imageneeded`,
`photo-needed`, `reqphoto`, … see `PHOTO` in
[`infoboxsweep/tasks.py`](infoboxsweep/tasks.py)); {{Photo requested}} or
any of its redirects, such as {{Reqphoto}}, or {{Image requested}}; or the
category added by hand.
Then MediaWiki parses the talk page as it would be, and the bot saves only if
it would leave every photograph request category. The edit summary names
the photo:

```wikitext
Removing photograph request ({{Photo requested}}): [[Ohio Statehouse]] has a photograph, [[:File:Ohio Statehouse.jpg]] ([[Wikipedia:Bots/Requests_for_approval/ZackBot_15|ZackBot 15]] - [[User:ZackBot/ImageReport#False_positives|false positive?]])
```

### Its report page

Every live `imagesweep run` keeps its row on
[User:ZackBot/ImageReport](https://en.wikipedia.org/wiki/User:ZackBot/ImageReport)
exactly as described [below](#the-report-page-on-wikipedia) for
InfoboxReport: a row added when the run starts, updated as it goes and
finished at the end (started, finished, duration, categories, talk pages
found, checked, changed, manual review, result), and a "Needs manual
review" list of pages and errors.


**Thumbnails.** ImageReport's "Needs manual review" table has an Image
column, with an 80px thumbnail of each page's lead image, so most can be
judged at a glance. A non-free image is only linked ("non-free image"), as
non-free images may only be shown in articles (WP:NFCC#9).
## The report page on Wikipedia

Every live run keeps a row about itself on
[User:ZackBot/InfoboxReport](https://en.wikipedia.org/wiki/User:ZackBot/InfoboxReport),
or `--report-page`. The page has two sections:

```wikitext
{{User:ZackBot/Header}}
Runs of [[User:ZackBot|ZackBot]]'s task removing infobox requests ...

== Runs ==
{| class="wikitable"
! Started (UTC) !! Finished (UTC) !! Duration !! Categories !! Talk pages found !! Checked !! Changed !! Manual review !! Result
<!-- InfoboxSweep: new runs go below this line -->
|- data-run="20261111T051702.104322"
| 2026-11-11 05:17 || — || — || — || — || 0 || 0 || 0 || started
|- data-run="20261104T051701.551920"
| 2026-11-04 05:17 || 2026-11-04 09:41 || 4 h 24 min || 412 || 38,120 || 38,120 || 2,904 || [[#Needs manual review|17]] || finished (1 error)
|}

== Needs manual review ==
<!-- InfoboxSweep review start -->
Updated 2026-11-04 09:41 (UTC), by the run that started 2026-11-04 05:17. 17 pages need manual review.
{| class="wikitable sortable"
! Page !! Article !! Why
|-
| [[:Talk:Joe Bloggs]] || [[Joe Bloggs]] || <nowiki>the article does not exist</nowiki>
...
|}
<!-- InfoboxSweep review end -->
```

- **When it's updated.** The run adds its row as soon as it starts (with its
  start time, saying "started"), updates it once the tree is walked (with the
  categories and talk pages found), every half hour as it goes (on the hour
  and the half hour, or `--progress-minutes N`; `0` for none), and gives the
  final numbers when it ends: when it finished, how long it took, how many
  talk pages it checked and how many it changed, how many need manual review,
  and how it ended (finished, finished early as asked, stopped, and why),
  with the number of errors.
- **The review list is the current run's.** A run clears the "Needs manual
  review" section as it starts, then lists the pages it leaves for a human
  as it finds them, with each progress report ("so far") and at the end.
  Earlier runs' lists are gone from the page, but each run's row keeps them:
  once a run has finished, its "Manual review" count links to the revision
  of the page with its own list, `[[Special:PermanentLink/…#Needs manual
  review|17]]`. The bot saves its final report, then makes a second, small
  edit, to the row only, to link the revision it has just saved. (While a
  run is going, the count links to the section on the page, which is that
  run's list.) Its local report has the full list too. At most 2,000 are
  shown on the page. Errors are listed with the pages for review.
- **Rows.** Each row's hidden `data-run` says which run it is, so a run
  updates its own. New runs go at the top. The table keeps the 100 newest.
- **Runs that died.** A run whose job was killed can't finish its row, which
  goes on saying "running". When the next run starts, it marks rows that
  haven't been updated for two hours as "interrupted".
- **Editing by hand.** Everything above the
  `<!-- InfoboxSweep: new runs go below this line -->` line, and other
  sections, are kept as they are. If that line or the table is gone, the bot
  starts the page again. The bot finds its review section by the heading
  "Needs manual review", or by its hidden
  `<!-- InfoboxSweep review start/end -->` markers if the heading has gone.
  Text added in the section outside the markers is kept. If the markers have
  been deleted (say, clearing the old list by hand), the bot replaces the
  section, up to the next heading, and adds them back. Any second "Needs
  manual review" section is taken out, so there's only ever one.
- **Failures.** If the page can't be saved at the end of a run, that's an
  error in the local report, and the run exits with 1. An edit conflict is
  tried again.
- **Dry runs** never edit it.

A bot password with only the *Edit existing pages* grant can't create pages,
so create `User:ZackBot/InfoboxReport` (with any text) before the first live
run.

## Safeguards

- **Dry run by default.** Nothing is saved without `--live`.
- **Talk pages of articles only.** A live run edits only namespace 1.
  `--namespace` (such as `119` for Draft talk) is for dry runs only.
- **Checked with MediaWiki before every save** (see above).
- **Respects `{{bots}}` and `{{nobots}}`.**
- **No edit wars.** At the start of each run the bot reads its own
  contributions (`User:ZackBot`'s, for a dry run) for the last 183 days,
  `--repeat-days N`, and notes the talk pages it took this task's request
  off. If a request is back on one of them, someone has put it back, so the
  bot doesn't take it off again: the page goes to manual review, with a
  link to the bot's earlier edit. `--repeat-days 0` turns this off.
- **Emergency stop.** A live run checks
  [User:ZackBot/Run](https://en.wikipedia.org/wiki/User:ZackBot/Run), or
  `--run-page`, before it starts, before every edit and with every progress
  report. If it doesn't say `yes`, the run stops, and its only edit after
  that is to its own row, saying when the Run page was changed and by whom.
  It's the same page DeprecBot uses, so one edit stops both.
- **Bot flag.** A live run refuses to start unless the account has the `bot`
  right. `--trial` allows approved trial edits without it, and starts each
  edit summary with "BRFA trial".
- **Rate limits.** Edits are at least `put_throttle` seconds apart (10, in
  the example `user-config.py`). Pywikibot waits whenever Wikipedia's servers
  are lagged or Wikipedia rate-limits the bot.
- **Errors.** An error on one page is logged and reported, and the run
  carries on. If Wikidata can't be read for a batch (its lag over 300
  seconds, the `maxlag` the bot sends with its Wikidata reads instead of
  Pywikibot's 30, or Wikidata down), that batch's pages are skipped, not
  counted as errors, and left for the next run. The run stops after five failures in a row, or at the first
  error every save would hit (the bot blocked, the wiki read-only).
- **Stopping cleanly.** `--stop-file PATH`, or SIGTERM from `toolforge jobs
  delete`, stops the run before its next page or edit, and it still reports
  on the wiki: its row says "stopped prematurely by the bot operator at …",
  and the edit log gets its edits. SIGTERM leaves the job about 30 seconds
  before it's killed, so the bot then saves its last reports without
  waiting `put_throttle` between them.
- **Starting again** needs no checkpoint: talk pages the bot fixed leave the
  category, so a new run finds only the rest.

## Going live

Each task needs its own approval at
[Wikipedia:Bots/Requests for approval](https://en.wikipedia.org/wiki/Wikipedia:Bots/Requests_for_approval).
`infoboxsweep` is approved as
[ZackBot 10](https://en.wikipedia.org/wiki/Wikipedia:Bots/Requests_for_approval/ZackBot_10),
which its edit summaries link, so it needs no `--trial`. `imagesweep`'s
summaries link
[ZackBot 15](https://en.wikipedia.org/wiki/Wikipedia:Bots/Requests_for_approval/ZackBot_15)
(`PHOTO_BRFA` in [`infoboxsweep/__init__.py`](infoboxsweep/__init__.py), or
`--brfa`); until that's approved, run it with `--trial`.

1. At [Special:BotPasswords](https://en.wikipedia.org/wiki/Special:BotPasswords),
   logged in as ZackBot, make a bot password named `infoboxsweep` with the
   *High-volume (bot) access* and *Edit existing pages* grants.
2. Copy [`deploy/user-config.example.py`](deploy/user-config.example.py) to
   `user-config.py`, and put the bot password in `user-password.py`, as the
   example describes. Both files are git-ignored.
3. Make sure [User:ZackBot/Run](https://en.wikipedia.org/wiki/User:ZackBot/Run)
   says `yes`, and create
   [User:ZackBot/InfoboxReport](https://en.wikipedia.org/wiki/User:ZackBot/InfoboxReport)
   and [User:ZackBot/ImageReport](https://en.wikipedia.org/wiki/User:ZackBot/ImageReport)
   with any text.
4. Do a dry run, and check its report in `out/`:

   ```bash
   infoboxsweep run --limit 500
   ```

5. Run it for real, a few edits at first:

   ```bash
   infoboxsweep run --live --trial --max-edits 50     # a BRFA trial
   infoboxsweep run --live                            # once approved
   ```

## BRFA trials and the edit log

For a trial approved at Bots/Requests for approval, a live run with
`--trial` needs no bot flag and starts each edit summary with "BRFA trial:".
`--edit-log TITLE` lists each edit it makes at the end of a wiki page, for
the trial's record:

```wikitext
# [[Special:Diff/1234567]] - [[Ohio Statehouse]]/[[Talk:Ohio Statehouse]]
```

That's the edit's diff, the article found to have what was asked for, and
the talk page edited. The lines go straight after the page's last line, so
the numbered list carries on from run to run: ten runs of `--max-edits 10`
make one list of 100. The bot adds the run's edits with each progress
report and at the end, so a run stopped part way still logs what it did.
Create the page first, with any text: the bot password can't create pages.

For the photograph task's trial of 100 edits, 10 at a time:

```bash
runimages --trial --max-edits 10 --edit-log "User:ZackBot/BRFA Log"
```

Run it ten times (`toolforge jobs delete images` between runs), checking the
edits and the log each time. The bot doesn't count across runs, so stop at
100 lines.

**A section for each run.** `--log-section NAME` puts each run's edits in a
section of their own, `== NAME ==`, at the end of the page. `{n}` in the
name is the next number after the page's sections of that name, so runs are
numbered without your counting them. For an extended trial of 20 runs of 50:

```bash
runimages --trial --max-edits 50 --shuffle --edit-log "User:ZackBot/BRFA Log" --log-section "Extended trial - Run {n}"
```

**A sample from across the tree.** The bot goes through the pages in the
order it finds them, so a run limited to 50 edits takes them from the first
categories, mostly A to Z. `--shuffle` goes through them in a random order
instead, so each run's edits come from all over the tree. The local report
gives the seed; `--seed N` goes through them in the same order again.

The first gives `== Extended trial - Run 1 ==`, the next `Run 2`, and so on;
each section's numbered list starts at 1. A run with no edits makes no
section, so doesn't use up a number. A name without `{n}` is one section
that every run adds to.

## Running on Toolforge

Set up as for ZackBotPy (see its README), with the checkout at
`~/InfoboxSweep` (`/data/project/zackbot/InfoboxSweep`):

```bash
ssh <your-shell-name>@login.toolforge.org
become zackbot
git clone https://github.com/zackmann08/InfoboxSweep.git ~/InfoboxSweep
toolforge jobs run setup-ibox --image python3.13 --wait \
  --command "cd /data/project/zackbot/InfoboxSweep && python3 -m venv venv && venv/bin/pip install -e ."
```

ZackBotPy's `user-config.py` works here too: `PYWIKIBOT_DIR` already points
Pywikibot at it, for every job. Add the `infoboxsweep` bot password to its
`user-password.py`, or give this checkout its own pair of files.

Then add `source ~/InfoboxSweep/deploy/runibox.sh` to `~/.bashrc`, for:

```bash
runibox                          # infoboxes: a live run over the whole tree, as the job "needs-infobox"
runibox --max-edits 10           # options go to infoboxsweep run
runibox --dry-run --limit 500    # a dry run, as "dry-needs-infobox"
stopibox                         # stop "needs-infobox" cleanly, and wait until it has reported

runimages                        # photographs: the same, with imagesweep, as the job "images"
runimages --dry-run --limit 500  # as "dry-images"
stopimages                       # stop "images" cleanly

stop images                      # the same, by the job's name
stop needs-infobox               # or needs-infobox, dry-images, ibox-daily ...
stop --now images                # toolforge jobs delete: the bot still reports, quickly
```

`stop` stops InfoboxSweep's jobs by their stop files, cleanly. Any other job
goes to the `stop` that was defined before, such as ZackBotPy's from its
`deploy/rundep.sh`, so source `runibox.sh` after `rundep.sh` in `~/.bashrc`.

Each job writes its log to `~/<job>.err` (`~/needs-infobox.err`, `~/images.err`) and
its report to `~/InfoboxSweep/out/`. The two tasks can run at the same time:
they edit different talk pages' requests and report on different pages. To
run them every week,
[`deploy/jobs.example.yaml`](deploy/jobs.example.yaml) has a scheduled job
for each:

```bash
cp ~/InfoboxSweep/deploy/jobs.example.yaml ~/jobs.yaml   # or add it to the jobs.yaml you have
toolforge jobs load ~/jobs.yaml
```

## Usage

```
infoboxsweep [--lang en] [--family wikipedia] [-v] COMMAND ...
imagesweep   [--lang en] [--family wikipedia] [-v] COMMAND ...
```

Both take the same commands and options; `imagesweep`'s defaults are the
photograph task's (its category, report page and approval).

| Command | What it does |
|---|---|
| `tree` | Walks the category tree and prints what's in it: categories, depth, distinct pages, repeat listings, and subcategories not followed. `--list` prints every category and page. |
| `check TITLE` | For one article (or its talk page): whether it has an infobox (or a photograph) and why, what the bot would take off the talk page, and whether that would take it out of the request categories. Saves nothing. |
| `run` | The task. A dry run unless `--live` is given. |

Options for `run`:

| Option | Meaning |
|---|---|
| `--live` | Edit for real. Needs `user-config.py`. |
| `--trial` | Allow a live run without the bot flag, for approved BRFA trial edits. |
| `--category TITLE` | The root of the tree. Default: `Category:Wikipedia articles with an infobox request` (`imagesweep`: `Category:Wikipedia requested photographs`). Also taken by `tree`. |
| `--exclude-category TITLE` | Also leave out this category, its subcategories and every page in them. Repeatable. Category:Law articles needing an infobox is always left out of `infoboxsweep` runs. Also taken by `tree`. |
| `--page TITLE` | Only check this page (a talk page, or an article for its talk page), not the tree. Repeatable. |
| `--namespace N` | Check talk pages in namespace N instead of 1. Repeatable. Dry runs only. |
| `--limit N` | Stop after checking N talk pages. |
| `--max-edits N` | Stop after N edits (or, in a dry run, after finding N). |
| `--run-page TITLE` | The emergency-stop page. Default: `User:<account>/Run`. |
| `--report-page TITLE` | The report page. Default: `User:<account>/InfoboxReport` (`imagesweep`: `User:<account>/ImageReport`). `""` turns it off. |
| `--stop-file PATH` | Stop cleanly, still reporting on the wiki, once this file exists. `runibox` gives each job one, for `stopibox`. |
| `--progress-minutes N` | How often a live run updates the report page as it goes. Default: 30. `0`: only at the start, after the walk, and at the end. |
| `--brfa TITLE` | The bot approval linked from every edit summary. `""` leaves the link out. |
| `--edit-log TITLE` | In a live run, add a line for each edit, `# [[Special:Diff/N]] - [[Article]]/[[Talk:Article]]`, to the end of this page, for a BRFA trial (see [BRFA trials and the edit log](#brfa-trials-and-the-edit-log)). |
| `--repeat-days N` | Leave a talk page to a human, rather than take a request off it again, if the bot took this task's request off it in the last N days. Default: 183 (about six months); `0`: no such check. |
| `--strict` | `imagesweep`: events always go to review, and a biography's photo must be its subject's Wikidata image (see [Strict mode](#strict-mode---strict)). Off unless given. |
| `--shuffle` | Go through the pages in a random order, so a run limited by `--max-edits` or `--limit` takes them from across the tree. The local report gives the seed. |
| `--seed N` | The seed for `--shuffle`, to go through the pages in the same order as an earlier run. |
| `--log-section NAME` | With `--edit-log`, put this run's edits in a section of their own, `== NAME ==`; `{n}` in NAME is the next number after the page's sections of that name, as in `"Extended trial - Run {n}"`. |
| `--summary-suffix TEXT` | Added to the end of every edit summary. |
| `--out-dir DIR` | Where the report goes. Default: `out`. |

`run` exits with 0 when it finishes, 1 if any page had an error or the run
stopped part way, and 2 if it refused to start.

## Documentation on Wikipedia

[`docs/wikipedia-page.wiki`](docs/wikipedia-page.wiki) is the bot's documentation
page for Wikipedia editors: what the tasks do and the rules they follow, in
wikitext to paste onto the wiki. Keep it up to date with any change to how the
bot decides, what it edits or how it reports.

## Development

Before pushing, run the same checks GitHub runs:

```bash
ruff check .               # lint
mypy                       # type-check
coverage run -m pytest     # tests
coverage report            # fails below 95% of lines and branches covered
pytest -m live             # read-only tests against the real Wikipedia
```

[GitHub Actions](.github/workflows/ci.yml) runs lint, type checks and the
tests on Python 3.11 to 3.13 for every push and pull request, and with the
oldest dependencies `pyproject.toml` allows. The
[Live workflow](.github/workflows/live.yml) runs the live tests every Monday.
No ordinary test touches a real wiki: they use the fake wiki in
[`tests/fakes.py`](tests/fakes.py), which has the same methods as
`infoboxsweep.wiki.Wiki`.

### Project layout

A run goes `cli` → `bot`, which runs one of the tasks in `tasks`: it walks the
tree (`tree`), checks each article (`infobox`, or `photo`), takes the request
off its talk page (`request`), and writes the reports (`report`,
`wikireport`). Only `wiki` talks to the wiki.

| Path | Contents |
|---|---|
| `infoboxsweep/cli.py` | The command line. |
| `infoboxsweep/bot.py` | A run: pre-flight checks, the page loop, checking with MediaWiki, saving, edit summaries, the report page. |
| `infoboxsweep/tree.py` | Walking the category tree, every level, each page once. |
| `infoboxsweep/tasks.py` | The two tasks: each one's category, request template and parameters, how it checks an article, its report page and wording. |
| `infoboxsweep/infobox.py` | Whether an article has an infobox. |
| `infoboxsweep/photo.py` | Whether an article has a photograph of its subject. |
| `infoboxsweep/request.py` | Taking a request off a talk page's wikitext. |
| `infoboxsweep/report.py` | The text report of a run. |
| `infoboxsweep/wikireport.py` | The report page on the wiki: the Runs table and the review list. |
| `infoboxsweep/wiki.py` | Everything the bot asks of the wiki, through Pywikibot. |
| `infoboxsweep/wikitext.py` | Small wikitext helpers. |
| `deploy/` | `user-config.example.py`, the `runibox`, `runimages`, `stopibox` and `stopimages` shortcuts, and example scheduled jobs. |
| `tests/` | The test suite. `tests/fakes.py` is the fake wiki. |

## License

GNU General Public License v3.0. See [LICENSE](LICENSE).
