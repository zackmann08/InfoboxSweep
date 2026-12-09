"""Everything the bot asks of the wiki, in one place.

The rest of the bot reaches the wiki only through a Wiki object, which makes
it easy to see what the bot does there, and lets the tests use a fake wiki.
Pages are Pywikibot Page objects; the WikiPage protocol lists the parts of
them the bot relies on.
"""

import html
import logging
import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any, Protocol

import pywikibot

from .photo import FileInfo, LeadImage

log = logging.getLogger('infoboxsweep')

# Pages whose text is loaded in one API request.  The API cuts off any
# response over 12 MB, which 50 pages' text stays well under.  It's also
# the most titles a request may name without the bot flag.
BATCH = 50
TEMPLATE_NS = 10
CATEGORY_NS = 14
# The maxlag sent with Wikidata reads, in seconds.  Pywikibot sends 30 with
# every read; Wikidata's lag (which counts its query service's too) is
# often over that for hours, and Pywikibot then waits and retries 15 times,
# ever longer, before giving up on the batch.  Reading a few items puts no
# load on a lagged database worth waiting for, so the bot waits only when
# Wikidata is badly behind.
WIKIDATA_MAXLAG = 300


# The API timing out is ApiTimeoutError from Pywikibot 11.5, TimeoutError before.
_WIKIDATA_DOWN = (pywikibot.exceptions.MaxlagTimeoutError, pywikibot.exceptions.ServerError,
                  getattr(pywikibot.exceptions, 'ApiTimeoutError', None)
                  or pywikibot.exceptions.TimeoutError)


def _plain_text(value: object) -> str:
    """Extended metadata's HTML as plain text: without its tags, and its
    entities read; a description in several languages comes as one."""
    if not isinstance(value, str):
        return ''
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', value)).split())


class WikidataUnavailable(Exception):
    """Wikidata couldn't be read: lagged, or down."""


class WikiPage(Protocol):
    """The parts of a Pywikibot Page the bot uses (with Pywikibot's names,
    camelCase included)."""

    text: str
    latest_revision: Any   # a Pywikibot Revision: .timestamp and .user
    latest_revision_id: int   # after a save, the save's revision

    def title(self, *, with_ns: bool = True) -> str: ...
    def namespace(self) -> Any: ...
    def exists(self) -> bool: ...
    def isRedirectPage(self) -> bool: ...
    def getRedirectTarget(self) -> 'WikiPage': ...
    def isTalkPage(self) -> bool: ...
    def toggleTalkPage(self) -> 'WikiPage | None': ...
    def botMayEdit(self) -> bool: ...
    def save(self, *, summary: str, minor: bool, bot: bool, quiet: bool) -> None: ...


class Wiki:
    """A wiki, through Pywikibot."""

    def __init__(self, site: Any) -> None:
        self.site = site
        self.humans: set[str] = set()   # Wikidata items found to be humans

    # -- the account -------------------------------------------------------

    def login(self) -> str:
        """Log in with the account in user-config.py; return its name."""
        self.site.login()
        if not self.site.logged_in():
            raise RuntimeError('Could not log in: check the account name in user-config.py, '
                               'and the bot password in user-password.py')
        return str(self.site.username())

    def has_right(self, right: str) -> bool:
        return bool(self.site.has_right(right))

    def unthrottle_edits(self) -> None:
        """Save pages from now on without put_throttle seconds between
        saves: for the bot's last reports, when the run must stop quickly.
        Pywikibot still waits when the wiki says to (maxlag, ratelimited)."""
        throttle = self.site.throttle
        throttle.writedelay = throttle.mindelay = 0

    # -- pages -------------------------------------------------------------

    def page(self, title: str, ns: int = 0) -> WikiPage:
        """A page, not yet loaded.  ns is the namespace for titles without a
        prefix: 10 for templates."""
        page: WikiPage = pywikibot.Page(self.site, title, ns=ns)
        return page

    def load(self, titles: Iterable[str]) -> Iterator[WikiPage]:
        """The pages with these titles, their text loaded BATCH to a request,
        in the order given."""
        pages = [self.page(title) for title in titles]
        loaded = {page.title(): page
                  for page in self.site.preloadpages(pages, groupsize=BATCH)}
        # preloadpages leaves out pages that don't exist; give them as they are.
        for page in pages:
            yield loaded.get(page.title(), page)

    def text_of(self, title: str) -> str | None:
        """A page's text, or None if it doesn't exist."""
        page = self.page(title)
        return page.text if page.exists() else None

    def last_change(self, title: str) -> tuple[datetime, str | None] | None:
        """When a page was last changed, and by whom (None if hidden); None
        if the page doesn't exist."""
        page = self.page(title)
        if not page.exists():
            return None
        revision = page.latest_revision
        return revision.timestamp, revision.user or None

    def redirects_to(self, title: str) -> list[str]:
        """The other names, without the Template: prefix, of the template
        called title: the templates that redirect to it.  If title is itself
        a redirect, the template it redirects to, and those that redirect to
        that."""
        page = pywikibot.Page(self.site, title, ns=TEMPLATE_NS)
        names = []
        if page.exists() and page.isRedirectPage():
            page = page.getRedirectTarget()
            names.append(page.title(with_ns=False))
        names += [p.title(with_ns=False) for p in page.redirects(namespaces=[TEMPLATE_NS])]
        return [name for name in dict.fromkeys(names) if name != title]

    # -- categories --------------------------------------------------------

    def subcategories(self, category: str) -> list[str]:
        """The titles of the category's subcategories, one level down."""
        cat = pywikibot.Category(self.site, category)
        return [sub.title() for sub in cat.members(member_type=['subcat'])]

    def category_pages(self, category: str) -> Iterator[str]:
        """The titles of the pages in the category, not counting its
        subcategories and files: titles only, 5,000 to a request with the
        bot flag."""
        cat = pywikibot.Category(self.site, category)
        for page in cat.members(member_type=['page']):
            yield page.title()

    # -- what pages transclude, and how they'd be categorised -------------

    def transcluding(self, titles: list[str], candidates: Iterable[str]) -> dict[str, set[str]]:
        """{title: which of candidates it transcludes} for titles, BATCH to
        a request, through the API's prop=templates, asked only about the
        candidates.  Titles that transclude none are left out."""
        found: dict[str, set[str]] = {}
        for page in self._query_pages(titles, prop='templates', tllimit='max',
                                      tltemplates='|'.join(candidates)):
            used = {t['title'] for t in page.get('templates', [])}
            if used:
                found.setdefault(page['title'], set()).update(used)
        return found

    def _query_pages(self, titles: list[str], **params: Any) -> Iterator[dict[str, Any]]:
        """The pages of a query about titles, BATCH to a request, following
        continuation: each page as many times as the API gives it."""
        for start in range(0, len(titles), BATCH):
            request: dict[str, Any] = {'action': 'query', 'formatversion': 2,
                                       'titles': '|'.join(titles[start:start + BATCH]), **params}
            while True:
                data = self.site.simple_request(**request).submit()
                yield from data.get('query', {}).get('pages', [])
                if 'continue' not in data:
                    break
                request.update(data['continue'])

    def redirect_targets(self, templates: list[str]) -> dict[str, str]:
        """{template: the template it redirects to} for those of templates
        (without Template:) that are redirects, BATCH to a request."""
        found: dict[str, str] = {}
        for start in range(0, len(templates), BATCH):
            batch = templates[start:start + BATCH]
            data = self.site.simple_request(
                action='query', redirects=1, formatversion=2,
                titles='|'.join(f'Template:{name}' for name in batch)).submit()
            query = data.get('query', {})
            normalized = {n['to']: n['from'] for n in query.get('normalized', [])}
            for redirect in query.get('redirects', []):
                asked = normalized.get(redirect['from'], redirect['from'])
                found[asked.split(':', 1)[-1]] = redirect['to'].split(':', 1)[-1]
        return found

    def lead_images(self, titles: list[str]) -> dict[str, LeadImage]:
        """{title: its lead image} for those of titles that have one, as the
        PageImages extension chose it from the lead section: the free one
        (page_image_free) if there is one, or else the non-free one
        (page_image)."""
        found: dict[str, LeadImage] = {}
        for page in self._query_pages(titles, prop='pageprops',
                                      ppprop='page_image_free|page_image|wikibase_item'):
            props = page.get('pageprops', {})
            free = props.get('page_image_free')
            name = free or props.get('page_image')
            if name:
                found[page['title']] = LeadImage('File:' + name.replace('_', ' '), bool(free),
                                                 props.get('wikibase_item'))
        return found

    def wikidata_images(self, items: list[str]) -> dict[str, set[str]]:
        """{item: its images, with File:} for Wikidata items such as Q42: the
        values of their P18 (image) statements, BATCH to a request.  Items
        that are humans (P31 Q5) are noted in self.humans too."""
        repo = self.site.data_repository()
        found: dict[str, set[str]] = {}
        for start in range(0, len(items), BATCH):
            try:
                data = repo.simple_request(
                    action='wbgetentities', props='claims',
                    ids='|'.join(items[start:start + BATCH]),
                    maxlag=WIKIDATA_MAXLAG).submit()
            except _WIKIDATA_DOWN as error:
                raise WikidataUnavailable(f'{type(error).__name__}: {error}') from error
            for item, entity in data.get('entities', {}).items():
                names = set()
                for claim in entity.get('claims', {}).get('P18', []):
                    value = claim.get('mainsnak', {}).get('datavalue', {}).get('value')
                    if isinstance(value, str):
                        names.add('File:' + value.replace('_', ' '))
                found[item] = names
                if any(claim.get('mainsnak', {}).get('datavalue', {}).get('value', {}).get('id')
                       == 'Q5' for claim in entity.get('claims', {}).get('P31', [])
                       if isinstance(claim.get('mainsnak', {}).get('datavalue', {})
                                     .get('value'), dict)):
                    self.humans.add(item)
        return found

    def file_info(self, files: list[str]) -> dict[str, FileInfo]:
        """{file: its type, size and categories} for those of files (with
        File:) that exist, here or on Commons: the categories are Commons's,
        for a file there, by the file's extended metadata."""
        found: dict[str, FileInfo] = {}
        for page in self._query_pages(files, prop='imageinfo', iiprop='mime|size|extmetadata',
                                      iiextmetadatafilter='Categories|ImageDescription'):
            for info in page.get('imageinfo', [])[:1]:
                meta = info.get('extmetadata', {})
                categories = meta.get('Categories', {}).get('value', '')
                description = meta.get('ImageDescription', {}).get('value', '')
                found[page['title']] = FileInfo(
                    str(info.get('mime', '')), int(info.get('width', 0)),
                    int(info.get('height', 0)),
                    tuple(c for c in str(categories).split('|') if c),
                    _plain_text(description))
        return found

    def removals_since(self, user: str, since: datetime,
                       phrase: str) -> dict[str, tuple[datetime, int]]:
        """The talk pages user has edited since since with phrase in the
        edit summary ("Removing photograph request"), each with its latest
        such edit's time and revision: one request for every 500 edits."""
        found: dict[str, tuple[datetime, int]] = {}
        request: dict[str, Any] = dict(
            action='query', list='usercontribs', ucuser=user, ucnamespace=1,
            ucend=since.strftime('%Y-%m-%dT%H:%M:%SZ'), uclimit='max',
            ucprop='title|timestamp|comment|ids', formatversion=2)
        while True:
            data = self.site.simple_request(**request).submit()
            for edit in data.get('query', {}).get('usercontribs', []):
                if phrase in edit.get('comment', '') and edit['title'] not in found:
                    when = datetime.strptime(edit['timestamp'], '%Y-%m-%dT%H:%M:%SZ')
                    found[edit['title']] = (when.replace(tzinfo=UTC), edit['revid'])
            if 'continue' not in data:
                return found
            request.update(data['continue'])

    def categories_with(self, title: str, text: str) -> set[str]:
        """The categories, with Category:, the page title would be in with
        text, as MediaWiki parses it, without saving anything."""
        data = self.site.simple_request(
            action='parse', title=title, text=text, prop='categories',
            contentmodel='wikitext', formatversion=2).submit()
        return {'Category:' + c['category'].replace('_', ' ')
                for c in data['parse'].get('categories', [])}
