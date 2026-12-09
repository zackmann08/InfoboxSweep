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
                 # No infobox: a picture in the lead counts.
                 "[[Image:ted Raicer  2019.jpg|thumb|Raicer]]\n'''Ted Raicer''' ...",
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


# The leads of the three bad edits of the extended trial's Run 2, as they were
# on 1 December 2026: an infobox without an image, and beside it a picture of
# something else.
BAUMANN = """{{Short description|German architect (1934–2019)}}
{{Infobox architect
| name                  = Horst H. Baumann
| image                 =
| image_size            = <!-- If image is smaller than 250px -->
| birth_date            = {{birth date|1934|06|19|df=y}}
| embedded              = <!-- For embedding other infoboxes in this infobox -->
}}
[[File:Laserscapenov.jpg|thumb|Laserscape Kassel]]

'''Horst H. Baumann''' (19 June 1934 [[Aachen]] – 24 May 2019) was a German [[architect]].
"""
BROWN = """{{Short description|American soldier}}
{{Infobox military person
| name               = William Brown
| birth_date         = {{birth date|1761|02|12}}
| awards             = [[Badge of Military Merit]]
}}
[[Image:MeritBadge.jpg|200px|right|thumb|Badge of Military Merit]]
'''William Brown''' (1759&ndash;1808) was a soldier for the [[Continental Army]].
"""
YUENGLING = """{{Short description|American businessman (1876-1963)}}
{{Use mdy dates|date=June 2016}}
{{Infobox person
| image       =
| name        = Frank D. Yuengling
| caption     =
}}

[[File:FRANK D. YUENGLING MANSION.jpg|thumb|[[Frank D. Yuengling Mansion]], Pottsville]]

'''Frank D. Yuengling''' (September 27, 1876 – January 29, 1963) was an American businessman.
"""


def test_a_picture_beside_an_infobox_without_one_goes_to_a_human():
    for lead_text, file in [(BAUMANN, 'File:Laserscapenov.jpg'),
                            (BROWN, 'File:MeritBadge.jpg'),
                            (YUENGLING, 'File:FRANK D. YUENGLING MANSION.jpg')]:
        found = photo_verdict(LeadImage(file, True), JPEG, lead_text)
        assert not found.found, file
        assert found.review == (f'the infobox has no image; the lead image, [[:{file}]], is a '
                                'separate picture beside it: is it of the subject?')


def test_the_infobox_image_counts():
    filled = YUENGLING.replace('| image       =', '| image = Frank D Yuengling.jpg')
    assert photo_verdict(LeadImage('File:Frank D Yuengling.jpg', True), JPEG, filled).found
    # From Wikidata, in the infobox.
    fetched = BAUMANN.replace('| image                 =', '| image = {{#statements:P18}}')
    file = 'File:Horst Baumann 1990.jpg'
    assert photo_verdict(LeadImage(file, True), JPEG, fetched, {file}).found
    # Not a photograph at all: no photograph, not a human's job.
    found = photo_verdict(LeadImage('File:Kassel map.jpg', True), JPEG,
                          BAUMANN.replace('Laserscapenov.jpg', 'Kassel map.jpg'))
    assert not found.found and found.review is None
    # A designation list isn't an infobox: the picture beside it counts.
    listed = ("{{Infobox designation list\n| designation1 = Listed building\n}}\n"
              "[[File:Gosford House.jpg|thumb|Gosford House]]\n'''Gosford House''' ...")
    assert photo_verdict(LeadImage('File:Gosford House.jpg', True), JPEG, listed).found


ALMENAR = """{{Short description|Spanish architect and sports leader}}
{{Infobox person
| name = Francisco Almenar
| image = File:Pabellón del Automóvil.jpg
| image_size = 200px
| caption = General View of the Automobile Pavilion, next to the Circo Theater in 1909
| birth_name = Francisco Almenar Quinzá
}}
'''Francisco Almenar Quinzá''' (27 July 1876 – 7 March 1936) was a Spanish architect.
"""


def test_names_subject():
    from infoboxsweep.photo import names_subject
    # Francisco Almenar: a pavilion, in its name and its caption.
    assert not names_subject('Francisco Almenar', 'File:Pabellón del Automóvil.jpg', ALMENAR)
    # By the file's name: plain, run together, accents, a parenthetical.
    assert names_subject('Peter Strzok', 'File:StrzokPeter.jpeg', '')
    assert names_subject('Jean Rostand', 'File:RostandJean.jpg', '')
    assert names_subject('Clément Gosselin', 'File:Clement Gosselin 2019.jpg', '')
    assert names_subject('William Brown (soldier)', 'File:William Brown.jpg', '')
    assert not names_subject('William Brown (soldier)', 'File:Soldier statue.jpg', '')
    # By its caption: the infobox's, or the [[File:...]] link's.
    assert names_subject('Kurt Cobain', 'File:Nirvana around 1992 (cropped).jpg',
                         '{{Infobox person|image=Nirvana around 1992 (cropped).jpg'
                         '|caption=Cobain performing in 1992}}')
    assert names_subject('Ada Lovelace', 'File:Portrait 1840.jpg',
                         '[[File:Portrait 1840.jpg|thumb|upright|Ada, Countess of Lovelace]]')
    # Particles, initials and short words don't count as the name.
    assert not names_subject('Vincent van Gogh', 'File:Van der Valk.jpg', '')
    assert not names_subject('A. B. de la Cruz', 'File:Da la ab.jpg', '')
    assert names_subject('A. B. de la Cruz', 'File:Cruz in 1950.jpg', '')
    # Nothing to look for: given the benefit of the doubt.
    assert names_subject('Ed', 'File:Anything.jpg', '')


def test_is_biography():
    from infoboxsweep.photo import is_biography
    requests = ['Photo requested', 'Image requested', 'Reqphoto']
    assert is_biography('{{WikiProject banner shell|1=\n{{WikiProject Biography}}\n}}')
    assert is_biography('{{WPBiography|living=yes}}')
    assert is_biography('{{Image requested|date=April 2024|people of Spain}}', requests)
    assert is_biography('{{reqphoto|people}}', requests)
    assert not is_biography('{{Photo requested|buildings and structures}}', requests)
    assert not is_biography('{{WikiProject Architecture}}', requests)
    # "people" in a template that isn't a request doesn't count.
    assert not is_biography('{{Talk header|people}}', requests)


MILLER = """{{short description|American politician and businessperson (1903–1979)}}
{{Infobox person
| name                      = Charles E. Miller
| image                     = File:Charles E. Miller Library.jpg
| caption                   = Charles E. Miller Library
| occupation                = Businessman
}}
'''Charles E. Miller ''' (1902&ndash;1979) was an American politician and businessman.
"""


def test_a_thing_named_after_the_subject_is_not_the_subject():
    from infoboxsweep.photo import doubt_about_subject, names_subject, shows_a_thing
    file = 'File:Charles E. Miller Library.jpg'
    assert not names_subject('Charles E. Miller', file, MILLER)
    assert shows_a_thing('Charles E. Miller', file, MILLER)
    # Even as his Wikidata item's image, as it is: a library is a library.
    assert 'of something else, not Charles E. Miller' in doubt_about_subject(
        'Charles E. Miller', file, MILLER, wikidata_image=True)
    for title, name in [('Frank D. Yuengling', 'FRANK D. YUENGLING MANSION'),
                        ('James A. Campbell (Medal of Honor)',
                         'James A. Campbell Arlington National Cemetery'),
                        ('Rao Shekha', 'Maharao shekha statue'),
                        ('Joanna Vassa', 'Monument to Joanna Vassa, Abney Park Cemetery (02)')]:
        assert doubt_about_subject(title, f'File:{name}.jpg', '', True), name
    # Where they are, not what the picture is of.
    for title, name in [('Joseph Osmundson', 'Joseph Osmundson at the 2026 National Book '
                         'Awards Finalist Reading (cropped)'),
                        ('Karnam Malleswari', 'The weightlifter Karnam Malleswari bronze '
                         "medallist at Humanyun's Tomb")]:
        assert doubt_about_subject(title, f'File:{name}.jpg', '', False) is None, name
    # A surname that's also a thing: Arthur Church, John Hall.
    assert doubt_about_subject('Arthur Church', 'File:Arthur Church 1920.jpg', '', False) is None
    assert doubt_about_subject('John Hall (MP)', 'File:John Hall.jpg', '', False) is None


def test_strict_doubt():
    from infoboxsweep.photo import is_event, strict_doubt
    assert is_event('2019 West Pokot landslide') and is_event("2022 FAI Women's Cup final")
    assert not is_event('Charles E. Miller') and not is_event('1999er (band)')
    file = 'File:Landslide in Cusco, Peru - 2018.jpg'
    assert 'about an event (strict mode)' in strict_doubt(
        '2019 West Pokot landslide', file, '', biography=False, wikidata_image=False)
    # A biography: its subject's Wikidata image, and not a thing.
    assert strict_doubt('Doc Kauffman', 'File:Vib-Rola rear.jpg', '', biography=True,
                        wikidata_image=False) == (
        "the article is a biography, and its lead image, [[:File:Vib-Rola rear.jpg]], isn't "
        "Doc Kauffman's Wikidata image (strict mode): is it a photograph of Doc Kauffman?")
    assert strict_doubt('Doc Kauffman', 'File:Doc Kauffman.jpg', '', biography=True,
                        wikidata_image=True) is None
    assert 'of something else' in strict_doubt(
        'Charles E. Miller', 'File:Charles E. Miller Library.jpg', '', biography=True,
        wikidata_image=True)
    # Not a biography, nor an event: nothing more to ask.
    assert strict_doubt('Loch Arthur logboat', 'File:View across Loch Arthur.jpg', '',
                        biography=False, wikidata_image=False) is None


def test_a_document_is_not_a_photograph():
    # Gerrit Jan van Eijken: a scan of his registration of death, in Dutch.
    found = photo_verdict(LeadImage('File:Gerrit Jan van Eijken overlijdensaangifte 1879.jpg',
                                    True), JPEG,
                          "[[File:Gerrit Jan van Eijken overlijdensaangifte 1879.jpg|thumb]]\n"
                          "'''Gerrit Jan van Eijken''' was a Dutch composer.")
    assert not found.found and found.review is None
    assert found.evidence.endswith('its name has "aangifte": a document')
    for file, why in [("File:2022 FAI Women's Cup Final Match Programme.jpg", 'programme'),
                      ('File:Social Quicksands newspaper 1918.jpg', 'newspaper'),
                      ('File:Jan Smit geboorteakte 1850.jpg', 'akte'),
                      ('File:Heinrich Urkunde 1601.jpg', 'urkunde'),
                      ('File:Death certificate of John Doe.jpg', 'certificate')]:
        assert f'"{why}"' in not_a_photo(file), file
    # Not inside other words: Jakten (Swedish, "the hunt").
    assert not_a_photo('File:Jakten.jpg') is None
    assert not_a_photo('File:Ted Raicer 2019.jpg') is None


def test_commons_categories_that_say_it_is_not_a_photograph():
    from infoboxsweep.photo import not_a_photo_category
    # Yuta Shimozawa's infobox image is his signature.
    signature = FileInfo('image/jpeg', 1108, 1650,
                         ('CC-Zero', 'PD signature', 'Signatures of people from Japan',
                          'Yuta Shimozawa'))
    found = photo_verdict(LeadImage('File:Yuta Shimozawa2.jpg', True), signature,
                          '{{Infobox football biography\n| image = Yuta Shimozawa2.jpg\n}}')
    assert not found.found and found.review is None
    assert found.evidence.endswith('it\'s filed under "PD signature"')
    for category in ['Signatures of people from Japan', 'Coats of arms of the house of Salm',
                     'All non-free logos', 'Text logos', 'Locator maps of districts of Peru',
                     'Old maps of Bengal', '1952 documents of the United States',
                     'Military insignia images that should use vector graphics',
                     'Category:Emblem Schwere SS-Panzerabteilung 101']:
        assert not_a_photo_category([category]), category
    # Photographs of such things, and Commons's housekeeping, are no sign.
    for category in ['Photographs of the national flag of Cyprus',
                     'Files with coordinates missing SDC location of creation',
                     'License migration redundant', 'Film posters for Tamil-language films',
                     'Album covers', 'Yuta Shimozawa', 'Completed non-free use rationale logo '
                     'transclusions', 'National Register of Historic Places with known IDs']:
        assert not_a_photo_category([category]) is None, category


MAROTI = """{{Short description|Hungarian architect, sculptor, painter, and applied artist}}
[[File:Maróti-Atlantisz 1.jpg|thumb|Géza Maróti's plan of Atlantis mock-up]]{{One source}}
'''Géza Maróti''' (1875-1941) was a Hungarian architect, sculptor, painter, and applied artist.
"""


def test_the_subjects_work_is_not_the_subject():
    from infoboxsweep.photo import doubt_about_subject, shows_a_thing
    # The caption names him, but in the possessive: the picture is of his
    # plan, not of him; even if it were his Wikidata image.
    file = 'File:Maróti-Atlantisz 1.jpg'
    assert shows_a_thing('Géza Maróti', file, MAROTI)
    for wikidata_image in (False, True):
        assert 'of something else, not Géza Maróti' in doubt_about_subject(
            'Géza Maróti', file, MAROTI, wikidata_image=wikidata_image)


@pytest.mark.parametrize('caption, thing', [
    ("Mary Davys' comedy ''The Northern Heiress''", True),
    ('Kassandra, one of Mandl’s sculptures', True),
    ("Peter Strzok's official portrait", False),
    ("Strzok's 2018 testimony", False),
    ("Strzok at Bob's house", False),
    ('Harry S Truman in 1945', False),
    ('Église Sainte-Suzanne in Schaerbeek, designed by Combaz.', True),
    ("''We Come in Peace'' (2018) by Huma Bhabha at the Hirshhorn", True),
    ('Self-portrait by Rembrandt, 1660', False),
    ('Joe Smith, photographed by Annie Leibovitz', False),
])
def test_possessives(caption, thing):
    from infoboxsweep.photo import shows_a_thing
    title = {'Mary': 'Mary Davys', 'Kass': 'Peter Mandl', 'Harr': 'Harry S. Truman',
             'Égli': 'Jean Combaz', "''We": 'Huma Bhabha', 'Self': 'Rembrandt',
             'Joe ': 'Joe Smith'}.get(
        caption[:4], 'Peter Strzok')
    lead = f'[[File:X.jpg|thumb|{caption}]]'
    assert shows_a_thing(title, 'File:X.jpg', lead) is thing


def test_a_thing_in_another_language():
    from infoboxsweep.photo import shows_a_thing
    file = 'File:Eglise Sainte-Suzanne de Schaerbeek.JPG'
    assert shows_a_thing('Jean Combaz', file, f'[[{file}|thumb]]')


FITZPATRICK = """[[File:1893-05-06 Fitzpatrick Frankenstein of Hatfield.jpg|thumb|
"The Frankenstein of Hatfield", cartoon of [[Lord Salisbury]], 1893]]
'''Thomas Fitzpatrick''' (27 March 1860 &ndash; 16 July 1912) was an Irish political cartoonist.
"""


def test_a_cartoonists_cartoon_is_not_of_them():
    from infoboxsweep.photo import doubt_about_subject
    file = 'File:1893-05-06 Fitzpatrick Frankenstein of Hatfield.jpg'
    assert 'of something else' in doubt_about_subject(
        'Thomas Fitzpatrick (cartoonist)', file, FITZPATRICK, wikidata_image=False)


def test_a_cartoon_by_its_category_is_no_photograph():
    from infoboxsweep.photo import not_a_photo_category
    assert not_a_photo_category(['PD US', 'Political cartoons of Ireland']) == (
        'Political cartoons of Ireland')
    assert not_a_photo_category(['Cartoonists from Ireland']) is None


SINCLAIR = """[[File:Jamaica at the Colonial and Indian Exhibition, London, 1886.jpg|thumb|
''Jamaica at the Colonial and Indian Exhibition, London, 1886'', by C. Washington Eves which
reprinted Sinclair and Fyfe's report on the Jamaican exhibits.]]
'''Augustus Constantine Sinclair''' (c. 1834 – 27 January 1891) was a Jamaican printer.
"""
SINCLAIR_FILE = 'File:Jamaica at the Colonial and Indian Exhibition, London, 1886.jpg'


def test_a_book_by_the_subject_is_not_of_them():
    # "at" comes before his name, so isn't where he is: the caption is about
    # his and another's report.
    from infoboxsweep.photo import doubt_about_subject
    assert 'of something else' in doubt_about_subject(
        'Augustus Constantine Sinclair', SINCLAIR_FILE, SINCLAIR, wikidata_image=False)


def test_a_book_cover_by_its_category():
    from infoboxsweep.photo import doubt_about_subject, thing_category
    lead = f'[[{SINCLAIR_FILE}|thumb|Augustus Sinclair]]'
    assert thing_category(['PD Old', '1886 book covers']) == '1886 book covers'
    assert thing_category(['Portrait paintings of men', 'Augustus Sinclair']) is None
    assert doubt_about_subject('Augustus Constantine Sinclair', SINCLAIR_FILE, lead, True) is None
    assert 'of something else' in doubt_about_subject(
        'Augustus Constantine Sinclair', SINCLAIR_FILE, lead, True,
        categories=['1886 book covers'])


@pytest.mark.parametrize('caption, thing', [
    ("Sinclair and Fyfe's report", True),
    ("Sinclair & L. R. Fyfe's handbook", True),
    ('Augustus Sinclair at the Colonial and Indian Exhibition', False),
])
def test_joint_possessives_and_where(caption, thing):
    from infoboxsweep.photo import shows_a_thing
    lead = f'[[File:X.jpg|thumb|{caption}]]'
    assert shows_a_thing('Augustus Constantine Sinclair', 'File:X.jpg', lead) is thing


NEWPORT = """[[File:George Newport00.jpg|thumb|{{center|Plate from "On the Impregnation of the Ovum
in the Amphibia"}}]]
'''George Newport''' FRS (4 February 1803 – 7 April 1854) was an English entomologist.
"""


def test_a_plate_from_the_subjects_paper_is_not_of_them():
    from infoboxsweep.photo import doubt_about_subject
    assert 'of something else' in doubt_about_subject(
        'George Newport', 'File:George Newport00.jpg', NEWPORT, wikidata_image=False)


@pytest.mark.parametrize('description, thing', [
    ('"On the Impregnation of the Ovum in the Amphibia" by George Newport', True),
    ('George Newport, portrait by Joe Bloggs', False),
    ('Self-portrait by George Newport', False),
    ('', False),
])
def test_the_commons_description_says_its_by_the_subject(description, thing):
    from infoboxsweep.photo import shows_a_thing
    lead = '[[File:George Newport00.jpg|thumb]]'
    assert shows_a_thing('George Newport', 'File:George Newport00.jpg', lead,
                         description=description) is thing


@pytest.mark.parametrize('description, thing', [
    ('Photograph taken by myself of Joe Phillips to replace the inaccurate one.', False),
    ('Drawing by Joe Phillips', True),
    ('A drawing by J. Phillips', True),
    ('Captain Joe Phillips, a half-length portrait. It was commissioned in 1919 by Joe '
     'Phillips, a descendant of the sitter.', False),
])
def test_by_the_subject_only_by_name_and_first_sentence(description, thing):
    from infoboxsweep.photo import shows_a_thing
    lead = '[[File:Joe Phillips 2.jpg|thumb]]'
    assert shows_a_thing('Joe Phillips', 'File:Joe Phillips 2.jpg', lead,
                         description=description) is thing


def test_a_group_photo_at_a_hall_naming_no_one_is_not_a_thing():
    from infoboxsweep.photo import shows_a_thing
    file = ('File:Her Majesty Queen Elizabeth II and her Canadian Ministers at Rideau Hall '
            '1 July 1967.jpg')
    assert not shows_a_thing('Lawrence Pennell', file, f'[[{file}]]')
