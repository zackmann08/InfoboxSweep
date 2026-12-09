"""The tasks' settings, and how they check a batch of articles."""

from infoboxsweep.request import remove_requests, topics_of
from infoboxsweep.tasks import INFOBOX, PHOTO, TASKS
from tests.fakes import INFOBOX_ARTICLE, FakePage, FakeWiki


def test_tasks():
    assert TASKS == {'infoboxsweep': INFOBOX, 'imagesweep': PHOTO}
    assert PHOTO.root == 'Category:Wikipedia requested photographs'
    assert PHOTO.report == 'ImageReport' and INFOBOX.report == 'InfoboxReport'


def test_which_categories_are_followed():
    for name in ('Category:Wikipedia requested photographs in Ohio',
                 'Category:Wikipedia requested images of people',
                 'Category:Wikipedia requested pictures of buildings'):
        assert PHOTO.follows(name) and PHOTO.is_request_category(name)
    assert not PHOTO.follows('Category:Buildings in Ohio')
    assert not PHOTO.is_request_category('Category:Photographers from Ohio')
    assert PHOTO.keyword_text() == '"photograph" or "photo" or "image" or "picture"'


def test_check_infoboxes():
    wiki = FakeWiki(FakePage('A', INFOBOX_ARTICLE), FakePage('B', 'Text.'))
    wiki.transclusions['A'] = {'Template:Infobox'}
    found = INFOBOX.check(wiki, [wiki.page('A'), wiki.page('B')], ['Infobox requested'])
    assert found['A'].found and not found['B'].found


def test_check_photos():
    wiki = FakeWiki(FakePage('A'), FakePage('B'), FakePage('C'))
    wiki.photo('A').photo('B', 'File:Flag of B.jpg')
    found = PHOTO.check(wiki, [wiki.page(t) for t in 'ABC'], ['Image requested'])
    assert found['A'].found
    assert not found['B'].found and 'has "flag"' in found['B'].evidence
    assert found['C'].evidence == 'no lead image'
    assert INFOBOX.check(wiki, [], []) == {} and PHOTO.check(wiki, [], []) == {}


# A tree with topic categories.
TREE = ['Category:Wikipedia requested photographs',
        'Category:Wikipedia requested images of musicians',
        'Category:Wikipedia requested images of people of Washington',
        'Category:Wikipedia requested photographs in Ohio']


TOPICS = topics_of(TREE)


def remove(text, topics=TOPICS):
    return remove_requests(text, ['Image requested', 'Reqphoto', 'Photo requested'], TREE,
                           params=PHOTO.request_params, template_params=PHOTO.template_params,
                           topics=topics, details=PHOTO.details)


def test_request_names():
    # As on the English Wikipedia: {{Photo requested}} and its redirects,
    # and {{Image requested}}, a separate template.
    wiki = FakeWiki()
    wiki.photo_redirects = ['Reqphoto', 'Needs photo', 'Photo request']
    assert PHOTO.request_names(wiki) == ['Photo requested', 'Needs photo', 'Photo request',
                                         'Reqphoto', 'Image requested']
    assert INFOBOX.request_names(wiki) == ['Infobox requested', 'Infobox request']


def test_the_templates_harmless_parameters():
    for text in ['{{Photo requested|musicians|free=yes|collapsed=yes|in15=}}',
                 '{{Photo requested|1o=aviation|1r=Aviation|small=yes}}']:
        assert remove(text).changed and remove(text).specific == [], text
    assert remove('{{Photo requested|reason=blurry}}').specific == [
        '{{Photo requested}} asks for something particular: reason=blurry']
    assert remove('{{Photo requested|of=the 1932 building}}').specific == [
        '{{Photo requested}} asks for a photograph of the 1932 building (of=the 1932 '
        "building), which the bot can't check the lead image is"]


def test_topics_of():
    assert topics_of(TREE) == {'musicians', 'people of washington', 'ohio'}
    assert topics_of(['Category:Wikipedia_requested_images_of_Ships']) == {'ships'}


def test_kurt_cobain():
    # Talk:Kurt Cobain, as it was on 8 November 2026: the topics are fine,
    # but the reason says the current photo won't do.
    talk = ('{{Photo requested|musicians|people of Washington|reason=Current image and all '
            'other alternatives are very blurry and low-quality.}}')
    result = remove(talk)
    assert not result.changed
    assert result.specific == [
        '{{Photo requested}} asks for something particular: reason=Current image and all '
        'other alternatives are very blurry and low-quality.']
    # Without the reason, only topics: taken off.
    result = remove('{{Photo requested|musicians|People of Washington}}\nText')
    assert result.text == 'Text' and result.specific == []


def test_photo_requests_removed():
    for before, after in [
        ('{{WikiProject Ohio|needs-photo=yes}}', '{{WikiProject Ohio}}'),
        ('{{WikiProject Ohio|class=B|image-needed=y|importance=low}}',
         '{{WikiProject Ohio|class=B|importance=low}}'),
        ('{{Talk header}}\n{{Image requested}}\n== A ==', '{{Talk header}}\n== A =='),
        ('{{reqphoto|date=May 2020}}\nText', 'Text'),
        ('{{Image requested|}}\nText', 'Text'),
        ('[[Category:Wikipedia requested photographs]]\nText', 'Text'),
    ]:
        result = remove(before)
        assert result.text == after and result.specific == [], before


def test_particular_requests_are_left_for_a_human():
    for text, particular in [
        # Not a topic of the tree: a description of what's wanted.
        ('{{Image requested|the interior}}',
         '{{Image requested}} asks for something particular: the interior'),
        ('{{Image requested|musicians|the drummer}}',
         '{{Image requested}} asks for something particular: the drummer'),
        ('{{Image requested|of=the dam at night}}',
         "{{Image requested}} asks for a photograph of the dam at night (of=the dam at night), "
         "which the bot can't check the lead image is"),
        ('{{reqphoto|in=Ohio|in2=Kentucky}}',
         "{{Reqphoto}} asks for a photograph taken in Ohio (in=Ohio), which the bot can't "
         "check the lead image is"),
        ('{{Photo requested|musicians|in15=Seattle}}',
         "{{Photo requested}} asks for a photograph taken in Seattle (in15=Seattle), which the "
         "bot can't check the lead image is"),
        ('{{WikiProject Ohio|needs-photo=yes|photo-details=the interior}}',
         '{{WikiProject Ohio}} asks for something particular: photo-details=the interior'),
    ]:
        result = remove(text)
        assert not result.changed and result.specific == [particular]
    # An empty details parameter asks for nothing in particular.
    assert remove('{{WikiProject Ohio|needs-photo=yes|photo-details=}}').changed
    # Without a tree (with --page), unnamed values are taken as topics.
    assert remove('{{Image requested|the interior}}', topics=None).changed


def test_check_photos_asks_wikidata_once_a_batch():
    from tests.test_photo import TED_RAICER
    fetches = ("{{Infobox academic\n| image = {{#statements:P18}}\n}}\n"
               "Her text.\n== A ==\n")
    wiki = FakeWiki(FakePage('Named', 'Text'), FakePage('Vivienne', fetches),
                    FakePage('Empty', fetches.replace('Her', '{{Wargaming}} Her')),
                    FakePage('Ted', TED_RAICER))
    wiki.photo('Named', 'File:Named.jpg', item='Q1')
    wiki.photo('Vivienne', 'File:Vivienne.jpg', in_article=False, item='Q2')
    wiki.photo('Empty', 'File:Kriegsspiel 1824.jpg', in_article=False, item='Q3')
    wiki.photo('Ted', 'File:Kriegsspiel 1824.jpg', in_article=False, item='Q4')
    wiki.wikidata = {'Q2': {'File:Vivienne.jpg'}, 'Q3': set()}
    found = PHOTO.check(wiki, [wiki.page(t) for t in ('Named', 'Vivienne', 'Empty', 'Ted')],
                        ['Photo requested'])
    assert found['Named'].found and found['Vivienne'].found
    assert found['Vivienne'].evidence.endswith(', from Wikidata)')
    # Fetches P18, but its item has no image: the lead image is a sidebar's.
    assert not found['Empty'].found
    assert not found['Ted'].found
    # Every lead image's item, in one request.
    assert wiki.asked_wikidata == [['Q1', 'Q2', 'Q3', 'Q4']]
    # Named in the lead: whether it's also the item's image is noted.
    assert not found['Named'].wikidata_image and found['Vivienne'].wikidata_image


def test_request_names_lists_a_shared_redirect_once():
    from infoboxsweep.tasks import PHOTO
    from tests.fakes import FakeWiki
    wiki = FakeWiki()
    wiki.photo_redirects = ['Image requested', 'Reqphoto']
    assert PHOTO.request_names(wiki) == ['Photo requested', 'Image requested', 'Reqphoto']
