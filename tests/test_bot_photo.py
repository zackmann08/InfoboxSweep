"""A whole run of the photograph task, against the fake wiki."""

from infoboxsweep import PHOTO_CATEGORY
from infoboxsweep.bot import Bot
from infoboxsweep.photo import LeadImage
from infoboxsweep.tasks import PHOTO
from infoboxsweep.wikireport import review_lines
from tests.fakes import OHIO_PHOTOS, PEOPLE_PHOTOS, FakePage, FakeWiki, options
from tests.test_bot import Clock

TALK = '{{WikiProject banner shell|\n{{WikiProject Ohio}}\n}}\n{{Image requested}}\n'


def photo_wiki():
    wiki = FakeWiki()
    wiki.report_page = FakePage('User:ExampleBot/ImageReport', 'Placeholder.')
    wiki.add(wiki.report_page)
    wiki.tree(PHOTO_CATEGORY, subcats=[OHIO_PHOTOS, PEOPLE_PHOTOS, 'Category:Ohio'])
    for name in ('Statehouse', 'Lake', 'Flagged', 'Logo PNG', 'Pending', 'Interior'):
        wiki.add(FakePage(name, "'''Text'''"))
    wiki.add(FakePage('Talk:Statehouse', TALK), FakePage('Talk:Lake', TALK),
             FakePage('Talk:Flagged', TALK), FakePage('Talk:Logo PNG', TALK),
             FakePage('Talk:Pending', TALK),
             FakePage('Talk:Interior', '{{Image requested|the dome inside}}'),
             FakePage('Talk:John Doe', '{{WikiProject Biography|needs-photo=yes}}'),
             FakePage('John Doe', "'''John Doe'''"))
    wiki.photo('Statehouse', 'File:Ohio Statehouse.jpg')
    wiki.photo('Flagged', 'File:Flag of Ohio.svg', mime='image/svg+xml')
    wiki.photo('Logo PNG', 'File:Lake Erie.png', mime='image/png')
    wiki.photo('John Doe', 'File:John Doe 2010.jpg')
    wiki.photo('Interior', 'File:Dome outside.jpg')
    wiki.tree(OHIO_PHOTOS, pages=['Talk:Statehouse', 'Talk:Lake', 'Talk:Flagged',
                                  'Talk:Logo PNG', 'Talk:Pending', 'Talk:Interior'])
    wiki.tree(PEOPLE_PHOTOS, pages=['Talk:John Doe', 'Talk:Statehouse'])
    wiki.tree('Category:Ohio', pages=['Talk:Should not be read'])
    return wiki


def run(wiki, tmp_path, **changes):
    bot = Bot(wiki, options(tmp_path, task=PHOTO, **changes), now=Clock())
    return bot, bot.run()


def test_dry_run(tmp_path):
    wiki = photo_wiki()
    bot, report = run(wiki, tmp_path)
    assert 'Category:Ohio' not in wiki.read
    assert report.categories == 3 and report.found == 7 and report.duplicates == 1
    assert report.checked == 7 and report.fulfilled == 3 and report.unfulfilled == 3
    assert [edit.talk for edit in report.edits] == ['Talk:Statehouse', 'Talk:John Doe']
    statehouse, doe = report.edits
    assert statehouse.removed == ['{{Image requested}}']
    assert statehouse.evidence == 'lead image [[:File:Ohio Statehouse.jpg]] (JPEG, 3000×2000)'
    assert doe.removed == ['needs-photo=yes from {{WikiProject Biography}}']
    reviews = {title: why for title, _, why in report.reviews}
    assert 'is a PNG: is it a photograph' in reviews['Talk:Logo PNG']
    assert reviews['Talk:Interior'] == (
        'the article has a photograph (lead image [[:File:Dome outside.jpg]] (JPEG, '
        '3000×2000)), but {{Image requested}} asks for something particular: the dome inside')
    assert 'without "photograph" or "photo" or "image" or "picture"' in reviews['Category:Ohio']
    assert wiki.saves == []
    text = bot.report_path.read_text()
    assert bot.report_path.name.startswith('dry-run-photograph-')
    assert 'article has a photograph: 3' in text


def test_live_run(tmp_path):
    wiki = photo_wiki()
    _, report = run(wiki, tmp_path, live=True, progress_minutes=0)
    assert wiki.page('Talk:Statehouse').saved == [
        '{{WikiProject banner shell|\n{{WikiProject Ohio}}\n}}\n']
    assert wiki.page('Talk:Statehouse').summaries == [
        'Removing photograph request ({{Image requested}}): [[Statehouse]] has a photograph, '
        '[[:File:Ohio Statehouse.jpg]] '
        '([[Wikipedia:Bots/Requests_for_approval/ZackBot_15|ZackBot 15]] - '
        '[[User:ExampleBot/ImageReport#False_positives|false positive?]])']
    # Reported on its own page, not the infobox task's.
    page = wiki.report_page
    assert page.title() == 'User:ExampleBot/ImageReport'
    assert "task removing photograph requests" in page.text
    assert '[[:Category:Wikipedia requested photographs]]' in page.text
    assert ('|| 3 || 7 || 7 || 2 || [[Special:PermanentLink/'
            in page.text and '#Needs manual review|3]] || finished' in page.text)
    assert sorted(review_lines(page.text)) == ['Category:Ohio', 'Talk:Interior', 'Talk:Logo PNG']
    assert wiki.page('User:ExampleBot/InfoboxReport').saved == []


def test_still_in_a_photo_category(tmp_path):
    wiki = photo_wiki()
    wiki.sticky['Talk:Statehouse'] = {OHIO_PHOTOS}
    _, report = run(wiki, tmp_path, pages=('Statehouse',))
    [(_, _, why)] = report.reviews
    assert why.startswith('the article has a photograph, but after removing')


MUSICIANS = 'Category:Wikipedia requested images of musicians'
WASHINGTON = 'Category:Wikipedia requested images of people of Washington'


def cobain_wiki(talk):
    """Kurt Cobain as he was on 8 November 2026: the lead image a free JPEG,
    260×346, of him at the 1992 MTV Video Music Awards."""
    wiki = FakeWiki()   # {{Photo requested}} is a template, {{Reqphoto}} its redirect
    wiki.tree(PHOTO_CATEGORY, subcats=[MUSICIANS, WASHINGTON])
    wiki.add(FakePage('Kurt Cobain', "'''Kurt Donald Cobain''' was an American musician."),
             FakePage('Talk:Kurt Cobain', talk))
    wiki.photo('Kurt Cobain', 'File:Nirvana around 1992 (cropped).jpg', size=(260, 346),
               caption='Cobain performing with [[Nirvana (band)|Nirvana]] in 1992')
    wiki.tree(MUSICIANS, pages=['Talk:Kurt Cobain'])
    wiki.tree(WASHINGTON, pages=['Talk:Kurt Cobain'])
    return wiki


def test_kurt_cobain_asks_for_a_better_photo(tmp_path):
    talk = ('{{Talk header}}\n{{Photo requested|musicians|people of Washington|reason=Current '
            'image and all other alternatives are very blurry and low-quality.}}\n')
    _, report = run(cobain_wiki(talk), tmp_path)
    assert report.found == 1 and report.duplicates == 1 and report.fulfilled == 1
    assert report.edits == []
    [(title, article, why)] = report.reviews
    assert (title, article) == ('Talk:Kurt Cobain', 'Kurt Cobain')
    assert why == (
        'the article has a photograph (lead image [[:File:Nirvana around 1992 (cropped).jpg]] '
        '(JPEG, 260×346)), but {{Photo requested}} asks for something particular: '
        'reason=Current image and all other alternatives are very blurry and low-quality.')


def test_kurt_cobain_without_a_reason(tmp_path):
    _, report = run(cobain_wiki('{{Talk header}}\n{{Photo requested|musicians|people of '
                                'Washington}}\n'), tmp_path)
    [edit] = report.edits
    assert edit.removed == ['{{Photo requested}}'] and report.reviews == []
    assert '+{{Talk header}}' not in edit.diff and '-{{Photo requested|' in edit.diff


def test_the_article_is_a_redirect(tmp_path):
    # Even a request for something particular comes off: there's no article.
    wiki = FakeWiki()
    wiki.add(FakePage('Felubakshi', '#REDIRECT [[Phulbari]]', redirect_to='Phulbari'),
             FakePage('Talk:Felubakshi', '{{Talk header}}\n{{Photo requested|reason=blurry}}\n'))
    wiki.tree(PHOTO_CATEGORY, pages=['Talk:Felubakshi'])
    _, report = run(wiki, tmp_path)
    [edit] = report.edits
    assert edit.removed == ['{{Photo requested}}'] and report.reviews == []
    assert edit.summary.startswith('Removing photograph request ({{Photo requested}}): '
                                   '[[Felubakshi]] is a redirect to [[Phulbari]] (')


LOG = 'User:ExampleBot/BRFA Log'


def trial_wiki(n=25):
    wiki = FakeWiki()
    wiki.add(FakePage(LOG, 'Edits of the trial:'))
    for i in range(n):
        name = f'Building {i:02}'
        wiki.add(FakePage(name, "'''Text'''"),
                 FakePage(f'Talk:{name}', '{{Talk header}}\n{{Photo requested}}\n'))
        wiki.photo(name, f'File:{name}.jpg')
        wiki.tree(PHOTO_CATEGORY, pages=[f'Talk:{name}'])
    return wiki


def test_a_trial_logs_each_edit(tmp_path):
    wiki = trial_wiki()
    for _ in range(2):   # two runs of 10, as a trial of 100 would be done
        _, report = run(wiki, tmp_path, live=True, trial=True, max_edits=10,
                        progress_minutes=0, edit_log=LOG)
        assert len(report.edits) == 10 and report.wiki_log == f'saved to {LOG}'
    lines = wiki.page(LOG).text.split('\n')
    assert lines[0] == 'Edits of the trial:' and lines[-1] == ''
    entries = lines[1:-1]
    assert len(entries) == 20   # one numbered list, carried on from run to run
    first = wiki.page('Talk:Building 00')
    assert entries[0] == (f'# [[Special:Diff/{first.latest_revision_id}]] - '
                          '[[Building 00]]/[[Talk:Building 00]]')
    assert entries[19].endswith(' - [[Building 19]]/[[Talk:Building 19]]')
    assert wiki.page(LOG).summaries == [
        'Logging 10 edits of an imagesweep run '
        '([[Wikipedia:Bots/Requests for approval/ZackBot 15|ZackBot 15]])'] * 2
    assert first.summaries[0].startswith('BRFA trial: Removing photograph request')


def test_the_log_is_kept_up_as_the_run_goes(tmp_path):
    from datetime import UTC, datetime, timedelta

    from tests.test_bot import Clock
    wiki = trial_wiki(3)
    clock = Clock(start=datetime(2026, 11, 15, 12, 29, tzinfo=UTC), step=timedelta(minutes=1))
    bot = Bot(wiki, options(tmp_path, task=PHOTO, live=True, trial=True, edit_log=LOG,
                            progress_minutes=1), now=clock)
    report = bot.run()
    assert len(report.edits) == 3
    # Each edit logged once, however many reports there were.
    text = wiki.page(LOG).text
    assert text.count('# [[Special:Diff/') == 3
    assert len(wiki.page(LOG).saved) >= 1


def test_no_log_in_a_dry_run_or_without_edits(tmp_path):
    wiki = trial_wiki(2)
    _, report = run(wiki, tmp_path, max_edits=10, edit_log=LOG)
    assert report.edits and wiki.page(LOG).saved == [] and report.wiki_log is None
    wiki = trial_wiki(0)
    _, report = run(wiki, tmp_path, live=True, trial=True, edit_log=LOG, progress_minutes=0)
    assert wiki.page(LOG).saved == [] and report.wiki_log is None


def test_a_log_that_cannot_be_saved(tmp_path):
    from tests.fakes import SaveError
    wiki = trial_wiki(2)
    wiki.page(LOG)._save_errors = [SaveError('protected')]
    _, report = run(wiki, tmp_path, live=True, trial=True, edit_log=LOG, progress_minutes=0)
    assert report.wiki_log == f'not saved to {LOG}: SaveError'
    assert (LOG, 'SaveError: protected') in report.errors
    assert 'Edit log on the wiki: not saved' in report.text()


def test_log_line():
    from infoboxsweep.bot import log_line
    from infoboxsweep.report import Edit
    edit = Edit('Talk:A', 'A', [], '', '', '', saved=True, revid=123)
    assert log_line(edit) == '# [[Special:Diff/123]] - [[A]]/[[Talk:A]]'
    edit.revid = None
    assert log_line(edit) == '# (revision not known) - [[A]]/[[Talk:A]]'


def test_a_revision_that_cannot_be_told(tmp_path):
    from infoboxsweep.bot import _revision

    class Unknown:
        @property
        def latest_revision_id(self):
            raise ConnectionError('timed out')

        def title(self):
            return 'Talk:X'
    assert _revision(Unknown()) is None


def free_wiki(talk, *, free):
    wiki = FakeWiki()
    wiki.add(FakePage('Jane Doe', "'''Jane Doe'''"), FakePage('Talk:Jane Doe', talk))
    wiki.photo('Jane Doe', 'File:Jane Doe 2012.jpg', free=free)
    # "people" is a topic: Wikipedia requested photographs of people.
    wiki.tree(PHOTO_CATEGORY, subcats=[PEOPLE_PHOTOS])
    wiki.tree(PEOPLE_PHOTOS, pages=['Talk:Jane Doe'])
    return wiki


def test_a_request_for_a_free_photo_and_a_non_free_one(tmp_path):
    talk = '{{Talk header}}\n{{Photo requested|people|free=yes}}\n'
    _, report = run(free_wiki(talk, free=False), tmp_path)
    assert report.edits == []
    [(_, _, why)] = report.reviews
    assert why == ('the article has a photograph (lead image [[:File:Jane Doe 2012.jpg]] (JPEG, '
                   '3000×2000, non-free)), but the request asks for a free one: '
                   '{{Photo requested|free=yes}}')


def test_a_request_for_a_free_photo_that_is_met(tmp_path):
    talk = '{{Talk header}}\n{{Photo requested|people|free=yes}}\n'
    _, report = run(free_wiki(talk, free=True), tmp_path)
    assert len(report.edits) == 1 and report.reviews == []


def test_a_non_free_photo_without_free_asked_for(tmp_path):
    for talk in ('{{Photo requested|people}}', '{{Photo requested|people|free=no}}',
                 '{{WikiProject Biography|needs-photo=yes}}'):
        _, report = run(free_wiki(talk, free=False), tmp_path)
        assert len(report.edits) == 1 and report.reviews == [], talk


def test_stopped_by_the_operator_mid_batch(tmp_path):
    # As with "stop images", which runs toolforge jobs delete: the job gets
    # SIGTERM, and about 30 seconds before it's killed.  The run stops at
    # the next page, not the end of its batch of 50, and reports at once.
    import os
    import signal
    wiki = trial_wiki(30)
    wiki.report_page = FakePage('User:ExampleBot/ImageReport', 'Placeholder.')
    wiki.add(wiki.report_page)
    third = wiki.page('Talk:Building 02')
    real = third.save

    def save(**kwargs):
        real(**kwargs)
        os.kill(os.getpid(), signal.SIGTERM)   # arrives during the third edit
    third.save = save
    _, report = run(wiki, tmp_path, live=True, trial=True, edit_log=LOG, progress_minutes=0)
    assert len(report.edits) == 3 and report.stopped_by_operator
    assert wiki.unthrottled   # the last reports go without put_throttle
    assert ('stopped prematurely by the bot operator at 2026-11-07'
            in wiki.report_page.text)
    assert 'stopped prematurely by the bot operator' in wiki.report_page.summaries[-1]
    assert wiki.page(LOG).text.count('# [[Special:Diff/') == 3


def test_unthrottle_failing_does_not_stop_the_reports(tmp_path):
    wiki = trial_wiki(2)
    stop = tmp_path / 'stop'

    def broken():
        raise RuntimeError('no throttle')
    wiki.unthrottle_edits = broken
    original = wiki.category_pages

    def pages(category):
        stop.write_text('')
        return original(category)
    wiki.category_pages = pages
    _, report = run(wiki, tmp_path, live=True, trial=True, stop_file=stop, progress_minutes=0)
    assert report.stopped_by_operator and report.wiki_report.startswith('saved to')


SECTION = 'Extended trial - Run {n}'


def test_each_run_logs_to_a_section_of_its_own(tmp_path):
    wiki = trial_wiki(12)
    wiki.page(LOG).text = ('Edits of the trials.\n\n== Trial ==\n'
                           '# [[Special:Diff/1]] - [[A]]/[[Talk:A]]\n')
    for _ in range(3):
        run(wiki, tmp_path, live=True, trial=True, max_edits=4, progress_minutes=0,
            edit_log=LOG, log_section=SECTION)
    text = wiki.page(LOG).text
    assert text.startswith('Edits of the trials.\n\n== Trial ==\n# [[Special:Diff/1]]')
    sections = text.split('\n== ')
    assert [s.split(' ==')[0] for s in sections[1:]] == [
        'Trial', 'Extended trial - Run 1', 'Extended trial - Run 2', 'Extended trial - Run 3']
    for i, section in enumerate(sections[2:]):
        entries = [line for line in section.split('\n') if line.startswith('# ')]
        assert len(entries) == 4
        assert entries[0].endswith(f'[[Building {4 * i:02}]]/[[Talk:Building {4 * i:02}]]')
    assert wiki.page(LOG).summaries[-1] == (
        '/* Extended trial - Run 3 */ Logging 4 edits of an imagesweep run '
        '([[Wikipedia:Bots/Requests for approval/ZackBot 15|ZackBot 15]])')


def test_a_run_keeps_to_its_section_as_it_goes(tmp_path):
    from datetime import UTC, datetime, timedelta

    from tests.test_bot import Clock
    wiki = trial_wiki(60)   # more than a batch of 50: logged mid-run, and at the end
    clock = Clock(start=datetime(2026, 12, 1, 12, 29, tzinfo=UTC), step=timedelta(minutes=1))
    report = Bot(wiki, options(tmp_path, task=PHOTO, live=True, trial=True, edit_log=LOG,
                               log_section=SECTION, progress_minutes=1), now=clock).run()
    assert len(report.edits) == 60
    text = wiki.page(LOG).text
    # Written more than once, but one section, with each edit once.
    assert len(wiki.page(LOG).saved) == 2
    assert text.count('== Extended trial - Run') == 1 and text.count('# [[Special:Diff/') == 60


def test_a_section_without_a_number_is_added_to(tmp_path):
    wiki = trial_wiki(4)
    for _ in range(2):
        run(wiki, tmp_path, live=True, trial=True, max_edits=2, progress_minutes=0,
            edit_log=LOG, log_section='Extended trial')
    text = wiki.page(LOG).text
    assert text.count('== Extended trial ==') == 1 and text.count('# [[Special:Diff/') == 4


def test_shuffle_takes_pages_from_across_the_tree(tmp_path):
    wiki = trial_wiki(40)
    straight = [e.talk for e in run(wiki, tmp_path, max_edits=5)[1].edits]
    assert straight == [f'Talk:Building {i:02}' for i in range(5)]   # A to Z, as listed
    bot, report = run(wiki, tmp_path, max_edits=5, shuffle=True, seed=7)
    shuffled = [e.talk for e in report.edits]
    assert shuffled != straight and len(set(shuffled)) == 5
    assert report.seed == 7 and 'in a random order (--seed 7)' in bot.report_path.read_text()
    # The same seed, the same order.
    assert [e.talk for e in run(wiki, tmp_path, max_edits=5, seed=7)[1].edits] == shuffled
    # Every page once, whatever the order.
    _, report = run(wiki, tmp_path, shuffle=True)
    assert sorted(e.talk for e in report.edits) == sorted(straight + [
        f'Talk:Building {i:02}' for i in range(5, 40)])
    assert report.seed is not None


def test_ted_raicer_is_left_alone(tmp_path):
    # Special:Diff/1388946139: the request came off because of the
    # {{Wargaming}} sidebar's image.  It now stays.
    from tests.test_photo import TED_RAICER
    wiki = FakeWiki()
    wiki.add(FakePage('Ted Raicer', TED_RAICER),
             FakePage('Talk:Ted Raicer', '{{WikiProject Biography|needs-photo=yes}}'))
    wiki.photo('Ted Raicer', 'File:Kriegsspiel 1824.jpg', in_article=False)
    wiki.tree(PHOTO_CATEGORY, pages=['Talk:Ted Raicer'])
    _, report = run(wiki, tmp_path)
    assert report.edits == [] and report.reviews == [] and report.unfulfilled == 1


def almenar_wiki(*, item_image=False):
    """Francisco Almenar: a biography whose infobox shows a pavilion he
    designed (Special:Diff/1388984609)."""
    from tests.test_photo import ALMENAR
    wiki = FakeWiki()
    wiki.add(FakePage('Francisco Almenar', ALMENAR),
             FakePage('Talk:Francisco Almenar',
                      '{{Image requested|date=April 2024|people of Spain}}\n'
                      '{{WikiProject banner shell |class=C |1=\n{{WikiProject Biography}}\n'
                      '{{WikiProject Spain |importance=Low}}\n}}\n'))
    wiki.photo('Francisco Almenar', 'File:Pabellón del Automóvil.jpg', in_article=False,
               item='Q5')
    if item_image:
        wiki.wikidata = {'Q5': {'File:Pabellón del Automóvil.jpg'}}
    # "people of Spain" is a topic of the tree.
    wiki.tree(PHOTO_CATEGORY, subcats=['Category:Wikipedia requested photographs of people '
                                       'of Spain'])
    wiki.tree('Category:Wikipedia requested photographs of people of Spain',
              pages=['Talk:Francisco Almenar'])
    return wiki


def test_a_biography_whose_photo_does_not_name_its_subject(tmp_path):
    _, report = run(almenar_wiki(), tmp_path)
    assert report.edits == []
    [(title, article, why)] = report.reviews
    # Its caption names a theater: it's of something else.
    assert why == ('the article is a biography, but its lead image, [[:File:Pabellón del '
                   'Automóvil.jpg]], is by its file name, caption or Commons page of something '
                   'else, not Francisco Almenar: is it a photograph of Francisco Almenar?')


def test_a_biographys_wikidata_image_is_of_its_subject(tmp_path):
    # Its item's image is the subject's, whatever the file is called: Saad
    # al-Ateeq's is named in Arabic.
    wiki = almenar_wiki()
    wiki.photo('Francisco Almenar', 'File:سعد العتيق 2016.jpg', item='Q5')
    wiki.page('Francisco Almenar').text = wiki.page('Francisco Almenar').text.replace(
        '| image = File:Pabellón del Automóvil.jpg', '').replace(
        '| caption = General View of the Automobile Pavilion, next to the Circo Theater in '
        '1909', '')
    _, report = run(wiki, tmp_path)
    assert len(report.reviews) == 1   # not named, and not its item's image
    wiki.wikidata = {'Q5': {'File:سعد العتيق 2016.jpg'}}
    _, report = run(wiki, tmp_path)
    assert len(report.edits) == 1 and report.reviews == []


def test_a_wikidata_image_of_a_thing_is_still_a_thing(tmp_path):
    # Charles E. Miller's item has his library for its image: still a library.
    _, report = run(almenar_wiki(item_image=True), tmp_path)
    assert report.edits == [] and 'of something else' in report.reviews[0][2]


def test_not_a_biography_needs_no_name(tmp_path):
    wiki = almenar_wiki()
    talk = wiki.page('Talk:Francisco Almenar')
    talk.text = '{{Image requested|buildings}}\n{{WikiProject Architecture}}\n'
    wiki.tree(PHOTO_CATEGORY, pages=['Talk:Francisco Almenar'])
    wiki.tree('Category:Wikipedia requested photographs of buildings', pages=[])
    wiki.tree(PHOTO_CATEGORY, subcats=['Category:Wikipedia requested photographs of buildings'])
    _, report = run(wiki, tmp_path)
    assert len(report.edits) == 1


def strict_wiki():
    """Three pages a strict run judges differently: an event, a biography
    Wikidata says is a person (no Biography banner) with a photo not its
    item's, and one with its item's photo."""
    wiki = FakeWiki()
    for name in ('2019 West Pokot landslide', 'Doc Kauffman', 'Ada Lovelace'):
        wiki.add(FakePage(name, "'''Text'''"),
                 FakePage(f'Talk:{name}', '{{Talk header}}\n{{Photo requested}}\n'))
        wiki.tree(PHOTO_CATEGORY, pages=[f'Talk:{name}'])
    wiki.photo('2019 West Pokot landslide', 'File:Landslide in Cusco, Peru - 2018.jpg', item='Q1')
    wiki.photo('Doc Kauffman', 'File:Vib-Rola rear.jpg', item='Q2')
    wiki.photo('Ada Lovelace', 'File:Ada Lovelace portrait.jpg', item='Q3')
    wiki.human_items = {'Q2', 'Q3'}
    wiki.wikidata = {'Q3': {'File:Ada Lovelace portrait.jpg'}}
    return wiki


def test_strict_mode(tmp_path):
    # Not strict, as by default: all three come off.
    _, report = run(strict_wiki(), tmp_path)
    assert len(report.edits) == 3 and report.reviews == []
    # Strict: only the biography whose photo is its subject's Wikidata image.
    bot, report = run(strict_wiki(), tmp_path, strict=True)
    assert [edit.talk for edit in report.edits] == ['Talk:Ada Lovelace']
    reviews = {title: why for title, _, why in report.reviews}
    assert 'about an event (strict mode)' in reviews['Talk:2019 West Pokot landslide']
    assert "isn't Doc Kauffman's Wikidata image (strict mode)" in reviews['Talk:Doc Kauffman']


def test_the_review_page_shows_thumbnails(tmp_path):
    wiki = strict_wiki()
    wiki.report_page = FakePage('User:ExampleBot/ImageReport', 'Placeholder.')
    wiki.add(wiki.report_page)
    wiki.leads['Doc Kauffman'] = LeadImage('File:Vib-Rola rear.jpg', False, 'Q2')
    run(wiki, tmp_path, strict=True, live=True, trial=True, progress_minutes=0)
    text = wiki.report_page.text
    assert '! Page !! Article !! Image !! Why' in text
    assert ('| [[:Talk:2019 West Pokot landslide]] || [[2019 West Pokot landslide]] || '
            '[[File:Landslide in Cusco, Peru - 2018.jpg|80px]] || ') in text
    assert '[[:File:Vib-Rola rear.jpg|non-free image]]' in text   # non-free: a link


def test_wikidata_lagged_leaves_the_batch_for_the_next_run(tmp_path):
    # Wikidata too lagged to read: no errors, nothing to review and no
    # edits; the pages are skipped, and the next run tries them again.
    wiki = photo_wiki()
    wiki.photo('Statehouse', 'File:Ohio Statehouse.jpg', item='Q1')
    wiki.wikidata_down = True
    _, report = run(wiki, tmp_path, live=True)
    assert report.edits == [] and report.errors == []
    assert not [title for title in wiki.saves if title.startswith('Talk:')]
    assert not [title for title, _, _ in report.reviews if title.startswith('Talk:')]
    skipped = dict(report.skipped)
    assert skipped['Talk:Statehouse'] == ('Wikidata could not be read (lagged or down): left '
                                          'for the next run')
    assert report.stopped is None
