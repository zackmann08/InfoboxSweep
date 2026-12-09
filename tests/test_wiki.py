"""infoboxsweep.wiki, with stand-ins for Pywikibot's Site, Page and Category, to
check it asks Pywikibot for the right things."""

import pytest

from infoboxsweep import wiki as wiki_module
from infoboxsweep.wiki import BATCH, Wiki


class StubRevision:
    def __init__(self, timestamp, user):
        self.timestamp, self.user = timestamp, user


class StubPage:
    def __init__(self, site, title, ns=0):
        if ns == 10 and ':' not in title:
            title = 'Template:' + title
        self.site, self._title = site, title
        self.text = site.texts.get(title, '')
        self.latest_revision = site.revisions.get(title)

    def title(self, *, with_ns=True):
        return self._title.split(':', 1)[1] if not with_ns and ':' in self._title else self._title

    def exists(self):
        return self._title in self.site.texts

    def isRedirectPage(self):
        return self._title in self.site.redirect_targets

    def getRedirectTarget(self):
        return StubPage(self.site, self.site.redirect_targets[self._title])

    def redirects(self, *, namespaces):
        self.site.calls.append(('redirects', self._title, namespaces))
        return [StubPage(self.site, t) for t, target in self.site.redirect_targets.items()
                if target == self._title]


class StubCategory(StubPage):
    def members(self, *, member_type):
        self.site.calls.append(('members', self._title, member_type))
        return [StubPage(self.site, t) for t in self.site.members[self._title][member_type[0]]]


class StubRequest:
    def __init__(self, site, params):
        self.site, self.params = site, params

    def submit(self):
        self.site.calls.append(('request', dict(self.params)))
        return self.site.responses.pop(0)


class StubSite:
    def __init__(self, texts=None, logs_in=True):
        self.texts = texts or {}
        self.revisions, self.redirect_targets, self.members = {}, {}, {}
        self.responses = []
        self.logs_in, self._logged_in = logs_in, False
        self.calls = []

    def login(self):
        self._logged_in = self.logs_in

    def logged_in(self):
        return self._logged_in

    def username(self):
        return 'ExampleBot'

    def has_right(self, right):
        return right == 'bot'

    def preloadpages(self, pages, groupsize):
        pages = list(pages)
        self.calls.append(('preload', [p.title() for p in pages], groupsize))
        # Like Pywikibot's, as the API gives them: not in the order asked,
        # and without the missing ones.
        return [p for p in reversed(pages) if p.exists()]

    def simple_request(self, **params):
        return StubRequest(self, params)


@pytest.fixture(autouse=True)
def stub_pywikibot(monkeypatch):
    monkeypatch.setattr(wiki_module.pywikibot, 'Page', StubPage)
    monkeypatch.setattr(wiki_module.pywikibot, 'Category', StubCategory)


def test_login():
    assert Wiki(StubSite()).login() == 'ExampleBot'
    with pytest.raises(RuntimeError, match='Could not log in'):
        Wiki(StubSite(logs_in=False)).login()
    assert Wiki(StubSite()).has_right('bot')


def test_load_keeps_the_order_and_the_missing_pages():
    site = StubSite({'Talk:A': 'a', 'Talk:C': 'c'})
    pages = list(Wiki(site).load(['Talk:A', 'Talk:B', 'Talk:C']))
    assert [p.title() for p in pages] == ['Talk:A', 'Talk:B', 'Talk:C']
    assert [p.exists() for p in pages] == [True, False, True]
    assert site.calls == [('preload', ['Talk:A', 'Talk:B', 'Talk:C'], BATCH)]


def test_text_of_and_last_change():
    site = StubSite({'User:X/Run': 'yes'})
    site.revisions['User:X/Run'] = StubRevision('when', '')
    wiki = Wiki(site)
    assert wiki.text_of('User:X/Run') == 'yes' and wiki.text_of('Nope') is None
    assert wiki.last_change('User:X/Run') == ('when', None)
    assert wiki.last_change('Nope') is None


def test_redirects_to():
    site = StubSite()
    site.redirect_targets = {'Template:Infobox request': 'Template:Infobox requested'}
    assert Wiki(site).redirects_to('Infobox requested') == ['Infobox request']
    assert site.calls == [('redirects', 'Template:Infobox requested', [10])]


def test_redirects_to_a_redirect():
    # Asked about a redirect: the template it redirects to, and its other
    # redirects.
    site = StubSite({'Template:Reqphoto': '#REDIRECT', 'Template:Photo requested': 'x'})
    site.redirect_targets = {'Template:Reqphoto': 'Template:Photo requested',
                             'Template:Needs photo': 'Template:Photo requested'}
    assert Wiki(site).redirects_to('Reqphoto') == ['Photo requested', 'Needs photo']


def test_category_members():
    site = StubSite()
    site.members['Category:R'] = {'subcat': ['Category:S'], 'page': ['Talk:A', 'Talk:B']}
    wiki = Wiki(site)
    assert wiki.subcategories('Category:R') == ['Category:S']
    assert list(wiki.category_pages('Category:R')) == ['Talk:A', 'Talk:B']
    assert site.calls == [('members', 'Category:R', ['subcat']),
                          ('members', 'Category:R', ['page'])]


def test_transcluding_in_batches_with_continuation():
    site = StubSite()
    titles = [f'A{i}' for i in range(BATCH + 1)]
    site.responses = [
        {'query': {'pages': [{'title': 'A0', 'templates': [{'title': 'Template:Infobox'}]},
                             {'title': 'A1'}]},
         'continue': {'tlcontinue': '5|10|Infobox', 'continue': '||'}},
        {'query': {'pages': [{'title': 'A0', 'templates': [{'title': 'Module:Infobox'}]}]}},
        {'query': {'pages': [{'title': f'A{BATCH}',
                              'templates': [{'title': 'Template:Infobox'}]}]}},
    ]
    found = Wiki(site).transcluding(titles, ['Template:Infobox', 'Module:Infobox'])
    assert found == {'A0': {'Template:Infobox', 'Module:Infobox'},
                     f'A{BATCH}': {'Template:Infobox'}}
    requests = [call[1] for call in site.calls]
    assert requests[0]['titles'] == '|'.join(titles[:BATCH])
    assert requests[0]['tltemplates'] == 'Template:Infobox|Module:Infobox'
    assert requests[1]['tlcontinue'] == '5|10|Infobox'
    assert requests[2]['titles'] == f'A{BATCH}'


def test_categories_with():
    site = StubSite()
    site.responses = [{'parse': {'categories': [
        {'category': 'Film_articles_needing_infoboxes', 'hidden': True}]}}]
    assert Wiki(site).categories_with('Talk:A', 'text') == {
        'Category:Film articles needing infoboxes'}
    [(_, params)] = site.calls
    assert params == {'action': 'parse', 'title': 'Talk:A', 'text': 'text',
                      'prop': 'categories', 'contentmodel': 'wikitext', 'formatversion': 2}


def test_page():
    page = Wiki(StubSite({'Template:X': 'x'})).page('X', ns=10)
    assert page.title() == 'Template:X' and page.text == 'x'


def test_lead_images():
    from infoboxsweep.photo import LeadImage
    site = StubSite()
    site.responses = [{'query': {'pages': [
        {'title': 'A', 'pageprops': {'page_image_free': 'Ohio_Statehouse.jpg',
                                     'page_image': 'Ohio_Statehouse.jpg'}},
        {'title': 'B', 'pageprops': {'page_image': 'Poster.jpg'}},
        {'title': 'C', 'pageprops': {}}, {'title': 'D'}]}}]
    assert Wiki(site).lead_images(['A', 'B', 'C', 'D']) == {
        'A': LeadImage('File:Ohio Statehouse.jpg', True), 'B': LeadImage('File:Poster.jpg', False)}
    [(_, params)] = site.calls
    assert params['prop'] == 'pageprops'
    assert params['ppprop'] == 'page_image_free|page_image|wikibase_item'


def test_file_info():
    from infoboxsweep.photo import FileInfo
    site = StubSite()
    site.responses = [{'query': {'pages': [
        {'title': 'File:A.jpg', 'imagerepository': 'shared',
         'imageinfo': [{'mime': 'image/jpeg', 'width': 3000, 'height': 2000}]},
        {'title': 'File:Yuta Shimozawa2.jpg', 'imagerepository': 'shared',
         'imageinfo': [{'mime': 'image/jpeg', 'width': 1108, 'height': 1650, 'extmetadata': {
             'Categories': {'value': 'CC-Zero|PD signature|Signatures of people from Japan'}}}]},
        {'title': 'File:George Newport00.jpg', 'imagerepository': 'shared',
         'imageinfo': [{'mime': 'image/jpeg', 'width': 651, 'height': 899, 'extmetadata': {
             'ImageDescription': {'value': '<div class="description en">&quot;On the '
                                           'Impregnation&quot;\n by <a>George Newport</a></div>'},
             'Categories': {'value': 7}}}]},
        {'title': 'File:Odd.jpg', 'imagerepository': 'shared',
         'imageinfo': [{'mime': 'image/jpeg', 'width': 1, 'height': 1, 'extmetadata': {
             'ImageDescription': {'value': {'en': 'odd'}}}}]},
        {'title': 'File:Gone.jpg', 'missing': True}]}}]
    found = Wiki(site).file_info(['File:A.jpg', 'File:Yuta Shimozawa2.jpg',
                                  'File:George Newport00.jpg', 'File:Gone.jpg'])
    assert found.pop('File:Odd.jpg').description == ''
    assert found.pop('File:George Newport00.jpg') == FileInfo(
        'image/jpeg', 651, 899, ('7',), '"On the Impregnation" by George Newport')
    assert found == {
        'File:A.jpg': FileInfo('image/jpeg', 3000, 2000),
        'File:Yuta Shimozawa2.jpg': FileInfo('image/jpeg', 1108, 1650, (
            'CC-Zero', 'PD signature', 'Signatures of people from Japan'))}
    [(_, params)] = site.calls
    assert params['prop'] == 'imageinfo' and params['iiprop'] == 'mime|size|extmetadata'
    assert params['iiextmetadatafilter'] == 'Categories|ImageDescription'


def test_redirect_targets():
    site = StubSite()
    site.responses = [{'query': {
        'normalized': [{'from': 'Template:Film_infobox', 'to': 'Template:Film infobox'}],
        'redirects': [{'from': 'Template:Film infobox', 'to': 'Template:Infobox film'}],
        'pages': [{'title': 'Template:Infobox film'}, {'title': 'Template:Use dmy dates'}]}}]
    assert Wiki(site).redirect_targets(['Film_infobox', 'Use dmy dates']) == {
        'Film_infobox': 'Infobox film'}
    [(_, params)] = site.calls
    assert params['redirects'] == 1
    assert params['titles'] == 'Template:Film_infobox|Template:Use dmy dates'


def test_unthrottle_edits():
    class Throttle:
        writedelay = mindelay = 10
    site = StubSite()
    site.throttle = Throttle()
    Wiki(site).unthrottle_edits()
    assert site.throttle.writedelay == 0 and site.throttle.mindelay == 0


def test_wikidata_images():
    repo = StubSite()
    repo.responses = [{'entities': {
        'Q1': {'claims': {'P18': [
            {'mainsnak': {'datavalue': {'value': 'Vivienne_Anderson.jpg'}}},
            {'mainsnak': {'snaktype': 'novalue'}}]}},
        'Q2': {'claims': {}}}}]
    site = StubSite()
    site.data_repository = lambda: repo
    assert Wiki(site).wikidata_images(['Q1', 'Q2']) == {
        'Q1': {'File:Vivienne Anderson.jpg'}, 'Q2': set()}
    [(_, params)] = repo.calls
    assert params == {'action': 'wbgetentities', 'props': 'claims', 'ids': 'Q1|Q2',
                      'maxlag': 300}


def test_wikidata_humans():
    repo = StubSite()
    repo.responses = [{'entities': {
        'Q1': {'claims': {'P31': [{'mainsnak': {'datavalue': {'value': {'id': 'Q5'}}}}]}},
        'Q2': {'claims': {'P31': [{'mainsnak': {'datavalue': {'value': {'id': 'Q41176'}}}},
                                  {'mainsnak': {'snaktype': 'somevalue'}}]}},
        'Q3': {'claims': {'P31': [{'mainsnak': {'datavalue': {'value': 'odd'}}}]}}}}]
    site = StubSite()
    site.data_repository = lambda: repo
    wiki = Wiki(site)
    wiki.wikidata_images(['Q1', 'Q2', 'Q3'])
    assert wiki.humans == {'Q1'}


def test_removals_since():
    from datetime import UTC, datetime
    site = StubSite()
    site.responses = [
        {'query': {'usercontribs': [
            {'title': 'Talk:A', 'timestamp': '2026-11-01T10:00:00Z', 'revid': 3,
             'comment': 'BRFA trial: Removing photograph request ({{Photo requested}}): ...'},
            {'title': 'Talk:B', 'timestamp': '2026-10-01T10:00:00Z', 'revid': 2,
             'comment': 'Removing infobox request (...)'}]},
         'continue': {'uccontinue': '20261001|2', 'continue': '-||'}},
        {'query': {'usercontribs': [
            {'title': 'Talk:A', 'timestamp': '2026-09-01T10:00:00Z', 'revid': 1,
             'comment': 'Removing photograph request (...)'},
            {'title': 'Talk:C', 'timestamp': '2026-08-01T10:00:00Z', 'revid': 0}]}},
    ]
    since = datetime(2026, 6, 1, tzinfo=UTC)
    assert Wiki(site).removals_since('ZackBot', since, 'Removing photograph request') == {
        'Talk:A': (datetime(2026, 11, 1, 10, tzinfo=UTC), 3)}
    first, second = (call[1] for call in site.calls)
    assert first['list'] == 'usercontribs' and first['ucuser'] == 'ZackBot'
    assert first['ucnamespace'] == 1 and first['ucend'] == '2026-06-01T00:00:00Z'
    assert second['uccontinue'] == '20261001|2'


def test_wikidata_reads_wait_only_for_bad_lag():
    from infoboxsweep.wiki import WIKIDATA_MAXLAG
    repo = StubSite()
    repo.responses = [{'entities': {}}]
    site = StubSite()
    site.data_repository = lambda: repo
    Wiki(site).wikidata_images(['Q1'])
    [(_, params)] = repo.calls
    assert params['maxlag'] == WIKIDATA_MAXLAG == 300


@pytest.mark.parametrize('error', ['MaxlagTimeoutError', 'ServerError', 'ApiTimeoutError'])
def test_wikidata_unavailable(error):
    import pywikibot

    from infoboxsweep.wiki import WikidataUnavailable

    class Down:
        def submit(self):
            raise getattr(pywikibot.exceptions, error)('lagged')
    site = StubSite()
    site.data_repository = lambda: type('Repo', (), {'simple_request': lambda self, **p: Down()})()
    with pytest.raises(WikidataUnavailable, match='lagged'):
        Wiki(site).wikidata_images(['Q1'])
