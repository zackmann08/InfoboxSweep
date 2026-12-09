"""Does an article have a photograph of its subject?

Not every image will do: an icon such as {{Commons category}}'s, a map, a
flag or a logo isn't a photograph of the subject.  The bot decides from the
article's **lead image**, and only from that:

1. **Which image.**  MediaWiki's PageImages extension picks each article's
   lead image: on the English Wikipedia, only from the images in the lead
   section (above the first heading, which is where infoboxes are), never
   from those marked ``notpageimage`` (as icons in navboxes and maintenance
   templates are), scoring them by size and position.  It is the image
   that represents the article in search results, link previews and the
   apps.  The bot reads it from the page's properties: ``page_image_free``
   for a free image, or failing that ``page_image`` for a non-free one.  An image further
   down the article never counts.  No lead image: no photograph.

   PageImages also picks images that templates in the lead bring in, such
   as a sidebar's ({{Wargaming}} on Ted Raicer, whose infobox has no
   image).  So the lead image must be named in the lead section's own
   wikitext: in the infobox's image parameter, a [[File:...]] link,
   {{Multiple image}} and so on.  One that isn't came from a template, and
   doesn't count: no photograph.  One the lead fetches from Wikidata, the
   subject's own image (P18), counts: {{Infobox academic|image=
   {{#statements:P18}}}}, as on Vivienne Anderson (academic).
2. **Is it a photograph?**  Then it reads the file's type and size:

   - its name says it isn't one: ``map``, ``locator``, ``flag``, ``logo``,
     ``icon``, ``coat of arms``, ``seal``, ``signature``, ``diagram``,
     ``placeholder``, ``replace this image`` and the like (NOT_PHOTO_WORDS):
     no photograph;
   - SVG, or not an image at all (a video, a PDF, a sound file): no
     photograph, as photographs aren't SVGs;
   - under 200 pixels on its longer side: an icon, so no photograph;
   - PNG or GIF, which are mostly screenshots, scans and drawings but are
     sometimes photographs: left for a human;
   - JPEG (or TIFF, WebP, HEIF): a photograph.
Free or not doesn't matter: a non-free (fair-use) photograph counts too,
unless the request asks for a free one ({{Photo requested|free=yes}}): then
the page is left for a human (see Bot._process).

So the bot takes a request off only for a full-size JPEG-type image,
picked by MediaWiki as the article's lead image, whose name doesn't say it's
a map, flag, logo or the like.  Whether it shows the subject itself is
taken on trust from it being the lead image: what an editor put at the top
of the article, or in its infobox, to show what the article is about.
"""

import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass

import mwparserfromhell

from .infobox import Verdict, is_infobox_name
from .wikitext import normalize_template_name, strip_comments

__all__ = ['LeadImage', 'FileInfo', 'NOT_PHOTO_WORDS', 'NOT_PHOTO_PHRASES', 'MIN_SIZE',
           'photo_verdict', 'not_a_photo']

# Words in a file's name that say it isn't a photograph of the subject.
NOT_PHOTO_WORDS = frozenset({
    'map', 'maps', 'locator', 'location', 'locmap', 'flag', 'flags', 'logo', 'logos', 'logotype',
    'wordmark', 'icon', 'icons', 'seal', 'emblem', 'insignia', 'crest', 'coa', 'blason',
    'signature', 'autograph', 'symbol', 'pictogram', 'diagram', 'chart', 'graph', 'plan',
    'schematic', 'blank', 'placeholder', 'silhouette', 'banner', 'screenshot', 'cover',
    'poster', 'stub', 'nopic', 'noimage',
    # Documents: a scan of one is no photograph of the subject.
    'document', 'documents', 'certificate', 'register', 'registry', 'letter', 'letters',
    'manuscript', 'manuscripts', 'score', 'sheet', 'newspaper', 'clipping', 'obituary',
    'advertisement', 'advert', 'deed', 'census', 'passport', 'diploma', 'licence', 'license',
    'ticket', 'programme', 'brochure', 'leaflet', 'pamphlet', 'telegram', 'charter',
})
# Document words in other languages that come inside compound words, as in
# File:Gerrit Jan van Eijken overlijdensaangifte 1879.jpg (Dutch: registration
# of death): looked for anywhere in a word.
DOCUMENT_STEMS = ('aangifte', 'overlijdens', 'urkunde', 'oorkonde', 'handschrift',
                  'todesanzeige', 'sterbeurkunde', 'partitur', 'certificat',
                  'zeitungsausschnitt', 'krantenknipsel')
NOT_PHOTO_PHRASES = ('coat of arms', 'arms of', 'no image', 'replace this image',
                     'image needed', 'question mark', 'commons logo')

PHOTO_MIMES = frozenset({'image/jpeg', 'image/tiff', 'image/webp', 'image/heic', 'image/heif'})
MAYBE_PHOTO_MIMES = frozenset({'image/png', 'image/gif'})
MIN_SIZE = 200   # pixels, on the longer side


@dataclass(frozen=True)
class LeadImage:
    file: str     # with File:
    free: bool    # the bot doesn't mind which, but says
    item: str | None = None   # the article's Wikidata item, such as Q42


@dataclass(frozen=True)
class FileInfo:
    mime: str
    width: int
    height: int
    categories: tuple[str, ...] = ()   # the file's categories, Commons's for a file there
    description: str = ''              # its description, plain text, Commons's for a file there


# Commons categories that say a file isn't a photograph: a signature
# (File:Yuta Shimozawa2.jpg, in Yuta Shimozawa's infobox, is filed under
# "Signatures of people from Japan"), a logo, a coat of arms, a map, a
# document, an insignia, a cartoon ("Political cartoons of Ireland").
# Categories of photographs of such things ("Photographs of the national
# flag of Cyprus") don't count.
_NOT_PHOTO_CATEGORY_RE = re.compile(
    r'^(?:signatures\b|pd signature|pd textlogo|text logos\b|coats of arms\b|locator maps\b'
    r'|diagrams\b|emblems?\b)'
    r'|\b(?:logos|maps|insignia|documents|cartoons|caricatures)\b', re.IGNORECASE)
_PHOTOGRAPHS_CATEGORY_RE = re.compile(r'^(?:photographs|photos)\b', re.IGNORECASE)


def not_a_photo_category(categories: Iterable[str]) -> str | None:
    """The first of a file's categories that says it isn't a photograph, or
    None."""
    for category in categories:
        name = category.split(':', 1)[-1].replace('_', ' ').strip()
        if _NOT_PHOTO_CATEGORY_RE.search(name) and not _PHOTOGRAPHS_CATEGORY_RE.match(name):
            return name
    return None


def _words(file: str) -> tuple[set[str], str]:
    """The words of a file's name, without File: and its extension, and the
    name as words joined by spaces."""
    name = file.split(':', 1)[-1].rsplit('.', 1)[0].lower()
    words = [w for w in re.split(r'[^a-z0-9]+', name) if w]
    return set(words), ' '.join(words)


def not_a_photo(file: str) -> str | None:
    """Why a file's name says it isn't a photograph, or None."""
    words, joined = _words(file)
    hit = sorted(words & NOT_PHOTO_WORDS)
    if hit:
        return f'its name has "{hit[0]}"'
    for phrase in NOT_PHOTO_PHRASES:
        if f' {phrase} ' in f' {joined} ':
            return f'its name has "{phrase}"'
    for stem in DOCUMENT_STEMS:
        if any(stem in word for word in words):
            return f'its name has "{stem}": a document'
    # Dutch "akte" (a deed, a certificate), on its own or ending a word,
    # as in geboorteakte: not in "Jakten".
    if any(word == 'akte' or word.endswith('akte') for word in words):
        return 'its name has "akte": a document'
    return None


def _named(text: str) -> str:
    """text, or a file's name, for finding one in the other: comments gone,
    underscores as spaces, whitespace collapsed."""
    return ' '.join(strip_comments(text).replace('_', ' ').split())


def named_in(file: str, text: str) -> bool:
    """Whether the wikitext text names file (with File:), in any of the
    ways it can be written: [[File:X.jpg]], [[Image:x.jpg]], | image = X_.jpg,
    the first letter in either case."""
    name = _named(file.split(':', 1)[-1])
    if not name:
        return False
    body = _named(text)
    for variant in {name, name[:1].lower() + name[1:]}:
        # The whole name: after =, |, :, [ or a space, before |, ], }, < or the end.
        pattern = r'(?:^|(?<=[\s=|:\[]))' + re.escape(variant) + r'(?=$|[\s|\]}<])'
        if re.search(pattern, body):
            return True
    return False


# The lead section fetching the subject's image from Wikidata (property P18),
# as {{Infobox academic|image={{#statements:P18}}}} does on Vivienne Anderson
# (academic): {{#statements:P18}}, {{#property:P18}}, or a module asked for it.
_WIKIDATA_IMAGE_RE = re.compile(
    r'\{\{\s*#(?:statements|property)\s*:\s*P18\b'
    r'|\{\{\s*#invoke\s*:[^{}]*\bP18\b', re.IGNORECASE)


def fetches_wikidata_image(text: str) -> bool:
    """Whether the wikitext text fetches its subject's image from Wikidata."""
    return bool(_WIKIDATA_IMAGE_RE.search(strip_comments(text)))


def infobox_calls_in(text: str) -> list[str]:
    """The wikitext of each infobox called in text, outside other templates:
    {{Infobox person|...}}, and so on (not {{Infobox designation list}})."""
    return [str(template) for template in mwparserfromhell.parse(text).filter_templates(
                recursive=False)
            if is_infobox_name(normalize_template_name(template.name))]


def photo_verdict(lead: LeadImage | None, info: FileInfo | None,
                  lead_text: str | None = None,
                  wikidata_images: Collection[str] = ()) -> Verdict:
    """Whether an article whose lead image is lead, a file like info, has a
    photograph of its subject.  lead_text, the wikitext of its lead section,
    must name the file, if given: one that doesn't comes from a template,
    such as a sidebar's image, not from the article, unless the lead
    fetches the subject's image from Wikidata, and the lead image is one of
    wikidata_images, the item's images (with File:)."""
    if lead is None:
        return Verdict(False, 'no lead image')
    link = f'[[:{lead.file}]]'
    from_wikidata = beside_infobox = False
    if lead_text is not None:
        named = named_in(lead.file, lead_text)
        from_wikidata = (not named and fetches_wikidata_image(lead_text)
                         and lead.file in wikidata_images)
        if not named and not from_wikidata:
            return Verdict(False, f'the lead image, {link}, is not in the article\'s lead '
                                  'section itself: it comes from a template, such as a sidebar')
        # With an infobox, the subject's photo is the infobox's: a picture
        # beside an infobox without one is often of something else.
        boxes = infobox_calls_in(lead_text)
        beside_infobox = bool(boxes) and not any(
            named_in(lead.file, box) or (from_wikidata and fetches_wikidata_image(box))
            for box in boxes)
    if info is None:
        return Verdict(False, review=f'the lead image, {link}, could not be found: is it '
                                     'still there?')
    why = not_a_photo(lead.file)
    if why:
        return Verdict(False, f'the lead image, {link}, is not a photograph: {why}')
    category = not_a_photo_category(info.categories)
    if category:
        return Verdict(False, f'the lead image, {link}, is not a photograph: it\'s filed under '
                              f'"{category}"')
    kind = info.mime.split('/', 1)[-1].upper()
    if info.mime not in PHOTO_MIMES | MAYBE_PHOTO_MIMES:
        return Verdict(False, f'the lead image, {link}, is {kind}, not a photograph')
    if max(info.width, info.height) < MIN_SIZE:
        return Verdict(False, f'the lead image, {link}, is {info.width}×{info.height}: an '
                              'icon, not a photograph')
    if beside_infobox:
        return Verdict(False, review=f'the infobox has no image; the lead image, {link}, is a '
                                     'separate picture beside it: is it of the subject?')
    if info.mime in MAYBE_PHOTO_MIMES:
        return Verdict(False, review=f'the lead image, {link}, is a {kind}: is it a photograph '
                                     'of the subject?')
    free = '' if lead.free else ', non-free'
    wikidata = ', from Wikidata' if from_wikidata else ''
    return Verdict(True, f'lead image {link} ({kind}, {info.width}×{info.height}{free}'
                         f'{wikidata})', shown=link, free=lead.free, image=lead.file,
                   wikidata_image=lead.file in wikidata_images)


# -- is it of the subject? ------------------------------------------------------

# A biography's photograph should be of its subject: a portrait almost always
# names them, in its file name or its caption.  A picture of something else,
# such as a building they designed (Francisco Almenar's infobox image,
# File:Pabellón del Automóvil.jpg, "General View of the Automobile
# Pavilion"), doesn't.

# Banners that mark a talk page as a biography's, as normalize_template_name
# gives their names, lower case.
BIOGRAPHY_BANNERS = frozenset({'wikiproject biography', 'wpbiography', 'wpbio',
                               'wikiproject biographies', 'wp biography'})
# Words of a name too common to say who it is.
NAME_PARTICLES = frozenset({'de', 'del', 'della', 'der', 'den', 'di', 'da', 'do', 'dos', 'das',
                            'du', 'la', 'le', 'les', 'van', 'von', 'zu', 'the', 'of', 'and',
                            'jr', 'sr', 'bin', 'ibn', 'al', 'el', 'y', 'e', 'st', 'saint',
                            'sir', 'dr', 'ii', 'iii', 'iv'})


def is_biography(talk_text: str, request_names: Iterable[str] = ()) -> bool:
    """Whether a talk page says its article is a biography: a WikiProject
    Biography banner, or a request template for photographs of people
    ({{Photo requested|people of Spain}})."""
    requests = {normalize_template_name(name) for name in request_names}
    for template in mwparserfromhell.parse(talk_text).filter_templates(recursive=True):
        name = normalize_template_name(template.name)
        if name.lower() in BIOGRAPHY_BANNERS:
            return True
        if name in requests and any(
                not param.showkey and strip_comments(param.value).strip().lower()
                .startswith('people') for param in template.params):
            return True
    return False


def _plain(text: str) -> str:
    """text in lower case, without accents, as words joined by spaces."""
    decomposed = unicodedata.normalize('NFKD', text)
    bare = ''.join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return ' '.join(re.findall(r'[a-z0-9]+', bare))


def name_words(title: str) -> set[str]:
    """The words of an article's title that name its subject: without a
    parenthetical ("William Brown (soldier)"), particles or initials."""
    name = re.sub(r'\s*\([^)]*\)\s*$', '', title)
    return {word for word in _plain(name).split()
            if len(word) > 2 and word not in NAME_PARTICLES}


def captions(file: str, lead_text: str) -> list[str]:
    """The captions the lead section gives the image file: a [[File:...]]
    link's, and the caption (or alt) of an infobox that shows it."""
    found = []
    code = mwparserfromhell.parse(lead_text)
    for link in code.filter_wikilinks(recursive=True):
        if named_in(file, str(link.title)) and link.text:
            found.append(str(link.text).rsplit('|', 1)[-1])
    for template in code.filter_templates(recursive=True):
        if named_in(file, str(template)) or fetches_wikidata_image(str(template)):
            found += [str(param.value) for param in template.params
                      if re.search(r'caption|alt', str(param.name), re.IGNORECASE)]
    return found


# Words that make a name in a file's name or caption a thing's: something
# named after the subject, or of theirs, not the subject (File:Charles E.
# Miller Library.jpg, "FRANK D. YUENGLING MANSION.jpg").
THING_WORDS = frozenset({
    'library', 'libraries', 'building', 'buildings', 'house', 'houses', 'home', 'mansion',
    'hall', 'halls', 'tower', 'school', 'college', 'university', 'institute', 'academy',
    'church', 'cathedral', 'chapel', 'temple', 'mosque', 'synagogue', 'abbey',
    'museum', 'gallery', 'theatre', 'theater', 'cinema', 'hotel', 'inn', 'pub', 'tavern',
    'hospital', 'center', 'centre', 'station', 'airport', 'stadium', 'arena', 'park',
    'garden', 'gardens', 'bridge', 'street', 'avenue', 'road', 'square', 'plaza',
    'farm', 'estate', 'mill', 'factory', 'company', 'store', 'shop', 'ship', 'uss',
    'statue', 'bust', 'memorial', 'monument', 'plaque', 'marker', 'grave', 'gravestone',
    'headstone', 'tombstone', 'tomb', 'cemetery', 'mausoleum', 'medal', 'award',
    'trophy', 'stamp', 'coin', 'banknote', 'book', 'album', 'cover', 'poster',
    'tablet', 'graveyard', 'painting', 'sculpture', 'installation', 'castle', 'palace',
    # Their work: Géza Maróti's lead image is "Géza Maróti's plan of Atlantis
    # mock-up".
    'model', 'models', 'mock', 'mockup', 'maquette', 'plan', 'plans', 'design', 'designs',
    'drawing', 'drawings', 'sketch', 'sculptures', 'artwork', 'artworks', 'relief',
    'fresco', 'mosaic', 'window', 'vase', 'furniture',
    # A cartoonist's or an artist's prints: Thomas Fitzpatrick (cartoonist)'s
    # lead image is '"The Frankenstein of Hatfield", cartoon of Lord Salisbury'.
    'cartoon', 'cartoons', 'caricature', 'caricatures', 'illustration', 'illustrations',
    'engraving', 'engravings', 'lithograph', 'lithographs', 'etching', 'etchings',
    'woodcut', 'woodcuts', 'comic', 'comics',
    # Their writings: "... which reprinted Sinclair and Fyfe's report".
    'report', 'reports', 'handbook', 'pamphlet', 'frontispiece', 'catalogue', 'catalog',
    'magazine', 'journal', 'newspaper', 'edition',
    # A scientist's figures: George Newport's lead image is a "Plate from 'On
    # the Impregnation of the Ovum in the Amphibia'".
    'plate', 'plates', 'figure', 'figures', 'fig', 'specimen', 'specimens', 'diagram',
    # The same in the languages files are often named in: Jean Combaz's lead
    # image is File:Eglise Sainte-Suzanne de Schaerbeek.JPG.
    'eglise', 'iglesia', 'chiesa', 'kirche', 'kerk', 'igreja', 'kosciol', 'kostel',
    'basilique', 'basilica', 'chateau', 'schloss', 'kasteel', 'castello', 'castillo',
    'maison', 'villa', 'palais', 'palazzo', 'palacio', 'rathaus', 'stadhuis',
    'musee', 'museo', 'gare', 'bahnhof', 'pont', 'brucke', 'tombe', 'grab',
    'denkmal', 'monumento', 'immeuble', 'gebaude', 'edificio',
})
# Words after the subject's name in the possessive that still mean a
# picture of them: "Peter Strzok's official portrait".
PORTRAIT_WORDS = frozenset({'portrait', 'official', 'photo', 'photograph', 'picture',
                            'headshot', 'self', 'selfportrait', 'likeness', 'image'})
# Where a caption, or a file's name, says where the subject is, or what
# they're doing: "Joseph Osmundson at the National Book Awards", "Karnam
# Malleswari ... at Humayun's Tomb".  What follows is somewhere they are,
# not what the picture is of, so isn't looked at for THING_WORDS.
_WHERE_RE = re.compile(r' (?:at|in|with|during|speaking|visiting|attending|outside) ')


def _bare(text: str) -> str:
    """text in lower case, without accents, punctuation kept."""
    decomposed = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower()


def by_subject(text: str, title: str) -> bool:
    """Whether a text says the picture is by the subject, as in "Église
    Sainte-Suzanne in Schaerbeek, designed by Combaz", or George Newport's
    Commons description, "'On the Impregnation of the Ovum in the Amphibia'
    by George Newport": their work, wherever it is.  A self-portrait is by
    them and of them."""
    bare = _bare(text)
    if re.search(r'\bself\W?portrait|autoportrait|selbstbildnis', bare):
        return False
    words = name_words(title)
    for match in re.finditer(r'\bby\s+((?:[\w.]+\s*){1,4})', bare):
        # "by Combaz", "by George Newport", "by J. Phillips": after "by",
        # the name, with only the rest of a name, initials or particles
        # before it, not "by myself of Joe Phillips".
        for word in (w.strip('.') for w in match.group(1).split()):
            if word in words:
                return True
            if word not in NAME_PARTICLES and len(word) > 2:
                break
    return False


def _possessive(text: str, title: str) -> str | None:
    """What a text says is the subject's, in the possessive: "Géza Maróti's
    plan of Atlantis mock-up" gives "plan", a picture of something of theirs,
    not of them; or "by", for something by them ("designed by Combaz"); or
    None, as for "Peter Strzok's official portrait" or "Self-portrait by
    Rembrandt"."""
    bare = _bare(text)
    what = _what(bare, title)
    if by_subject(bare, title):
        return 'by'
    for word in name_words(title):
        # "Sinclair's report", or theirs and another's: "Sinclair and Fyfe's report".
        joint = r'(?:\s+(?:and|&)\s+(?:[\w.]+\s+){0,2}?[\w.]+)?'
        for match in re.finditer(rf'\b{re.escape(word)}{joint}[\'’]s?\s+([a-z0-9]+)', what):
            if match.group(1) not in PORTRAIT_WORDS and not match.group(1).isdigit():
                return match.group(1)
    return None


def _texts(file: str, lead_text: str) -> list[str]:
    """The image's file name and captions, plain."""
    return [_plain(strip_comments(text)) for text in
            [file.split(':', 1)[-1].rsplit('.', 1)[0], *captions(file, lead_text)]]


def _what(text: str, title: str) -> str:
    """What a text says the picture is of: if it names the subject before
    an "at", "in" ... ("Joseph Osmundson at the National Book Awards"),
    what comes before, as the rest says where they are; otherwise all of
    it ("Jamaica at the Colonial and Indian Exhibition ... which reprinted
    Sinclair and Fyfe's report")."""
    parts = _WHERE_RE.split(f' {text} ', 1)
    words = name_words(title)

    def named(part: str) -> bool:
        return any(re.search(rf'\b{re.escape(word)}', part) for word in words)
    # Cut, unless the subject is named only after the "at": a group photo
    # "... Canadian Ministers at Rideau Hall" names no one, and is cut.
    if len(parts) == 2 and not named(parts[0]) and named(parts[1]):
        return text
    return parts[0]


def _things(plain: str, title: str) -> set[str]:
    """The THING_WORDS in what a plain text says the picture is of (see
    _what), not in the subject's own name (Arthur Church, John Hall)."""
    what = _what(plain, title)
    return (set(what.split()) & THING_WORDS) - name_words(title)


# Commons categories that say a file is of a thing, not a person: a book
# cover (Augustus Constantine Sinclair's lead image is in "1886 book
# covers"), a title page, a poster, a building, a grave ...  Only for
# biographies: an article about a book or a church is well shown by them.
_THING_CATEGORY_RE = re.compile(
    r'^(?:\d{3,4}s? )?(?:book covers|title pages|frontispieces|covers of|posters|album covers'
    r'|buildings|churches|houses|graves|tombs|tombstones|gravestones|statues|monuments'
    r'|memorials|plaques|sculptures|bookplates|banknotes|postage stamps|stamps|coins)\b',
    re.IGNORECASE)


def thing_category(categories: Iterable[str]) -> str | None:
    """The first of a file's categories that says it's of a thing, or None."""
    for category in categories:
        name = category.split(':', 1)[-1].replace('_', ' ').strip()
        if _THING_CATEGORY_RE.match(name):
            return name
    return None


def _first_sentence(text: str) -> str:
    """A Commons description's first sentence, which says what the file is:
    the rest is often its history ("commissioned ... by William
    Rutherfurd, a descendant of the sitter")."""
    # Not at an initial: "A drawing by J. Phillips".
    return re.split(r'(?<=[.!?])(?<!\b[A-Z]\.)\s+(?=[A-Z])', text.strip(), maxsplit=1)[0]


def shows_a_thing(title: str, file: str, lead_text: str,
                  categories: Iterable[str] = (), description: str = '') -> bool:
    """Whether the image file's name, caption or Commons categories say it's
    of a thing: a library, a grave, a statue ... (THING_WORDS), not where
    someone is ("at the National Book Awards"); or its description on
    Commons says it's by the subject."""
    if thing_category(categories) or by_subject(_first_sentence(description), title):
        return True
    if any(_things(plain, title) for plain in _texts(file, lead_text)):
        return True
    raw = [file.split(':', 1)[-1].rsplit('.', 1)[0], *captions(file, lead_text)]
    return any(_possessive(strip_comments(text), title) for text in raw)


def is_event(title: str) -> bool:
    """Whether an article's title says it's about an event: it starts with a
    year, as "2019 West Pokot landslide" or "2022 FAI Women's Cup final"."""
    return bool(re.match(r'\d{4}\b', title))


def strict_doubt(title: str, file: str, lead_text: str, *, biography: bool,
                 wikidata_image: bool, categories: Iterable[str] = (),
                 description: str = '') -> str | None:
    """Why, in strict mode, a lead photograph may not be of the subject, or
    None if it surely is.  An event's photograph is of somewhere, or of
    something like it, as often as of it.  A biography's must be the
    subject's own Wikidata image, and not of a thing."""
    link = f'[[:{file}]]'
    if is_event(title):
        return (f'the article is about an event (strict mode): is its lead image, {link}, a '
                'photograph of the event itself?')
    if not biography:
        return None
    subject = re.sub(r'\s*\([^)]*\)\s*$', '', title)
    if shows_a_thing(title, file, lead_text, categories, description):
        return (f'the article is a biography, but its lead image, {link}, is by its file name, '
                f'caption or Commons page of something else, not {subject}: is it a photograph of '
                f'{subject}?')
    if not wikidata_image:
        return (f'the article is a biography, and its lead image, {link}, isn\'t '
                f'{subject}\'s Wikidata image (strict mode): is it a photograph of {subject}?')
    return None


def doubt_about_subject(title: str, file: str, lead_text: str,
                        wikidata_image: bool, categories: Iterable[str] = (),
                        description: str = '') -> str | None:
    """Why a biography's lead image, file, may not be of its subject, or
    None if it looks to be: its name or caption says it's of a thing (a
    library named after them, their grave), whatever Wikidata says, as an
    item's image is sometimes such a picture too (Charles E. Miller's is
    his library); or it doesn't name them, unless it's their Wikidata item's
    image."""
    subject = re.sub(r'\s*\([^)]*\)\s*$', '', title)
    link = f'[[:{file}]]'
    if shows_a_thing(title, file, lead_text, categories, description):
        return (f'the article is a biography, but its lead image, {link}, is by its file name, '
                f'caption or Commons page of something else, not {subject}: is it a photograph of '
                f'{subject}?')
    if not wikidata_image and not names_subject(title, file, lead_text):
        return (f'the article is a biography, but its lead image, {link}, doesn\'t name '
                f'{subject} in its file name or caption: is it a photograph of {subject}?')
    return None


def names_subject(title: str, file: str, lead_text: str) -> bool:
    """Whether the image file, by its name or its caption in the lead,
    names the subject of the article title, by any word of their name, and
    not as the name of a thing (a library named after them, their house)."""
    words = name_words(title)
    if not words:
        return True   # nothing to look for: don't hold it against the image
    for plain in _texts(file, lead_text):
        if _things(plain, title):
            continue   # the name, if there, is a thing's
        if words & set(plain.split()):
            return True
        # Run together, as in RostandJean.jpg: the longer words, anywhere.
        joined = plain.replace(' ', '')
        if any(len(word) >= 4 and word in joined for word in words):
            return True
    return False


def subject_doubt(title: str, file: str, lead_text: str, *, talk_text: str,
                  request_names: Iterable[str], human: bool, wikidata_image: bool,
                  strict: bool, categories: Iterable[str] = (),
                  description: str = '') -> str | None:
    """Why an article's lead photograph, file, may not be of its subject, or
    None: by the talk page's say if it's a biography (see doubt_about_subject),
    or, strict, also by Wikidata's (human), and stricter (see strict_doubt)."""
    biography = is_biography(talk_text, request_names)
    if strict:
        return strict_doubt(title, file, lead_text, biography=biography or human,
                            wikidata_image=wikidata_image, categories=categories,
                            description=description)
    if biography:
        return doubt_about_subject(title, file, lead_text, wikidata_image, categories,
                                   description)
    return None
