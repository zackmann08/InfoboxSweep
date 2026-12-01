"""Does an article have a photograph of its subject?"""

import pytest

from infoboxsweep.photo import FileInfo, LeadImage, not_a_photo, photo_verdict

JPEG = FileInfo('image/jpeg', 3000, 2000)


def test_a_free_jpeg_lead_image_is_a_photograph():
    found = photo_verdict(LeadImage('File:Ohio Statehouse.jpg', True), JPEG)
    assert found.found and found.review is None
    assert found.evidence == 'lead image [[:File:Ohio Statehouse.jpg]] (JPEG, 3000×2000)'
    assert found.shown == '[[:File:Ohio Statehouse.jpg]]'
    for mime in ('image/tiff', 'image/webp', 'image/heif'):
        assert photo_verdict(LeadImage('File:X.img', True), FileInfo(mime, 800, 600)).found


def test_no_lead_image():
    found = photo_verdict(None, None)
    assert not found.found and found.review is None and found.evidence == 'no lead image'


@pytest.mark.parametrize(('file', 'info', 'why'), [
    ('File:Ohio in United States.svg', FileInfo('image/svg+xml', 1000, 800), 'is SVG+XML'),
    ('File:Ohio County locator map.png', FileInfo('image/png', 800, 600), 'has "locator"'),
    ('File:Flag of Ohio.jpg', JPEG, 'has "flag"'),
    ('File:Coat of arms of Ohio.jpg', JPEG, 'has "coat of arms"'),
    ('File:Acme_Corp_logo.jpg', JPEG, 'has "logo"'),
    ('File:John Doe signature.jpg', JPEG, 'has "signature"'),
    ('File:Replace this image male.jpg', JPEG, 'has "replace this image"'),
    ('File:Commons-logo.svg', FileInfo('image/svg+xml', 12, 16), 'has "logo"'),
    ('File:Tiny thing.jpg', FileInfo('image/jpeg', 120, 90), 'an icon'),
    ('File:Clip.webm', FileInfo('video/webm', 1920, 1080), 'is WEBM'),
])
def test_not_a_photograph(file, info, why):
    found = photo_verdict(LeadImage(file, True), info)
    assert not found.found and found.review is None
    assert why in found.evidence


@pytest.mark.parametrize(('lead', 'info', 'why'), [
    (LeadImage('File:Building.png', True), FileInfo('image/png', 1200, 900),
     'is a PNG: is it a photograph'),
    (LeadImage('File:Old photo.gif', True), FileInfo('image/gif', 400, 300), 'is a GIF'),
    (LeadImage('File:Deleted.jpg', True), None, 'could not be found'),
])
def test_left_for_a_human(lead, info, why):
    found = photo_verdict(lead, info)
    assert not found.found and why in found.review


def test_words_not_parts_of_words():
    assert not_a_photo('File:Mapperley Park.jpg') is None   # "map" in "Mapperley"
    assert not_a_photo('File:Seattle skyline.jpg') is None
    assert not_a_photo('File:Map of Ohio.jpg') == 'its name has "map"'


def test_a_non_free_photograph_counts_too():
    found = photo_verdict(LeadImage('File:John Doe 2010.jpg', False), JPEG)
    assert found.found and found.review is None
    assert found.evidence == ('lead image [[:File:John Doe 2010.jpg]] (JPEG, 3000×2000, '
                              'non-free)')
    assert found.shown == '[[:File:John Doe 2010.jpg]]'
    # The other checks still apply to it.
    assert not photo_verdict(LeadImage('File:Acme logo.jpg', False), JPEG).found


# Ted Raicer's lead section, as it was on 1 December 2026: an infobox with
# no image, and {{Wargaming}}, a sidebar whose image, File:Kriegsspiel
# 1824.jpg, MediaWiki took for the lead image.
TED_RAICER = """{{Short description|Board game designer}}
{{Use mdy dates|date=September 2021}}
{{Infobox person
|name          = Ted Raicer
|image         =
|caption       =
|occupation    = [[Game designer]]
|website       = }}

'''Ted S. Raicer''' is a [[game designer]] who has worked on [[board game]]s.
{{Wargaming}}
"""


def test_a_lead_image_from_a_sidebar_does_not_count():
    found = photo_verdict(LeadImage('File:Kriegsspiel 1824.jpg', True), JPEG, TED_RAICER)
    assert not found.found and found.review is None
    assert found.evidence == ("the lead image, [[:File:Kriegsspiel 1824.jpg]], is not in the "
                              "article's lead section itself: it comes from a template, such "
                              "as a sidebar")


def test_a_lead_image_named_in_the_lead_counts():
    lead = LeadImage('File:Ted Raicer 2019.jpg', True)
    for text in [TED_RAICER.replace('|image         =', '|image = Ted_Raicer_2019.jpg'),
                 TED_RAICER.replace('|image         =', '|image = [[File:Ted Raicer 2019.jpg]]'),
                 '[[Image:ted Raicer  2019.jpg|thumb|Raicer]]\n' + TED_RAICER,
                 '{{Multiple image|image1=Ted Raicer 2019.jpg|image2=Other.jpg}}']:
        assert photo_verdict(lead, JPEG, text).found, text
    # Commented out, it isn't there.
    hidden = TED_RAICER.replace('|image         =', '|image = <!-- Ted Raicer 2019.jpg -->')
    assert not photo_verdict(lead, JPEG, hidden).found
    # Without a lead section to check, as before.
    assert photo_verdict(lead, JPEG).found


def test_named_in():
    from infoboxsweep.photo import named_in
    assert named_in('File:A b.jpg', '| image = A_b.jpg')
    assert named_in('File:A b.jpg', '[[file:a b.jpg]]')
    assert named_in('File:A b.jpg', '|image=A b.jpg|caption=x')
    assert named_in('File:A b.jpg', '{{Multiple image\n|image1=A b.jpg\n}}')
    # A name inside a longer one isn't it.
    assert not named_in('File:B.jpg', '| image = AB.jpg')
    assert not named_in('File:A b.jpg', '| image = A b.jpg.png')
    assert not named_in('File:', 'anything')


def test_a_lead_image_from_wikidata_counts():
    # Vivienne Anderson (academic): {{Infobox academic|image = {{#statements:P18}}}}.
    lead = ("{{Infobox academic\n| name = Vivienne Anderson\n| image = {{#statements:P18}}\n"
            "| birth_date = {{#statements:P569}}\n}}\n'''Vivienne Anderson''' is a professor.\n")
    image = LeadImage('File:RSNZ honours Christchurch 2025 Vivienne Anderson (cropped).jpg', True)
    hers = {image.file}   # her item's P18
    found = photo_verdict(image, JPEG, lead, hers)
    assert found.found and found.evidence.endswith(', from Wikidata)')
    for fetch in ('{{#property:P18}}', '{{#invoke:WikidataIB|getValue|P18|fetchwikidata=ALL}}',
                  '{{ #statements: P18 }}'):
        assert photo_verdict(image, JPEG, lead.replace('{{#statements:P18}}', fetch),
                             hers).found, fetch
    # Another property isn't the subject's image, and a comment is nothing.
    assert not photo_verdict(image, JPEG, lead.replace('P18', 'P154'), hers).found
    assert not photo_verdict(image, JPEG, lead.replace(
        '{{#statements:P18}}', '<!-- {{#statements:P18}} -->'), hers).found
    # Fetching P18, but the lead image isn't the item's: a sidebar's, say.
    assert not photo_verdict(image, JPEG, lead, set()).found
    assert not photo_verdict(image, JPEG, lead, {'File:Someone else.jpg'}).found
    # A sidebar's image is still a sidebar's.
    assert not photo_verdict(LeadImage('File:Kriegsspiel 1824.jpg', True), JPEG,
                             TED_RAICER).found
